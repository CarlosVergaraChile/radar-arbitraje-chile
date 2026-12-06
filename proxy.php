<?php
/**
 * proxy.php - Proxy ligero hacia The Odds API v4 (mismo origen que index.html: sin CORS).
 *
 * Clave API: config.php (lo genera el workflow de despliegue desde el secreto ODDS_API_KEY).
 *            Respaldo: ?key=XXXX (solo si config.php no existe).
 * Respuesta: el JSON de The Odds API tal cual + cabeceras de diagnostico:
 *   X-Quota-Remaining  creditos restantes de The Odds API
 *   X-Quota-Used       creditos usados
 *   X-Cache            HIT | MISS | STALE
 *   X-Cache-Age        antiguedad del dato en segundos
 *   X-Proxy-Status     OK | PING | ERROR
 *   X-Proxy-Warning    aviso legible (si corresponde)
 * ?ping=1 responde sin consultar la API (verifica el despliegue).
 */

header('Content-Type: application/json; charset=UTF-8');
header('Cache-Control: no-store, no-cache, must-revalidate');
header('X-Content-Type-Options: nosniff');
header('Access-Control-Expose-Headers: X-Quota-Remaining, X-Quota-Used, X-Cache, X-Cache-Age, X-Proxy-Status, X-Proxy-Warning');

const API_BASE      = 'https://api.the-odds-api.com/v4/sports/upcoming/odds/';
const CACHE_TTL     = 600;    // segundos que se reutiliza una respuesta (ahorra creditos)
const RESERVA       = 10;     // si quedan menos creditos no se consulta la API
const REINTENTO_MIN = 21600;  // con creditos bajos se reintenta recien tras 6 h
const STALE_MAX     = 7200;   // ante fallo de red/5xx se sirve cache de hasta 2 h
const HOST_OK       = 'carlosvergaradelrio.online';

function limpiar_cabecera($v) {
    return trim(preg_replace('/[\r\n]+/', ' ', (string)$v));
}

function salir($http, $payload, $extra = array()) {
    http_response_code($http);
    foreach ($extra as $k => $v) {
        if ($v !== null && $v !== '') {
            header($k . ': ' . limpiar_cabecera($v));
        }
    }
    echo is_string($payload) ? $payload : json_encode($payload, JSON_UNESCAPED_UNICODE);
    exit;
}

function error_json($http, $mensaje, $detalle, $key, $cuota = null, $usados = null) {
    if ($key !== '') {
        $mensaje = str_replace($key, '***', $mensaje);
        $detalle = str_replace($key, '***', (string)$detalle);
    }
    salir($http, array('error' => $mensaje, 'detalle' => $detalle, 'http' => $http), array(
        'X-Proxy-Status'    => 'ERROR',
        'X-Quota-Remaining' => $cuota !== null ? $cuota : 'N/A',
        'X-Quota-Used'      => $usados,
    ));
}

/* ---- Ping: no toca la API ni gasta creditos ---- */
if (isset($_GET['ping'])) {
    salir(200, array(
        'ok'     => true,
        'proxy'  => 'radar-arbitraje',
        'php'    => PHP_VERSION,
        'curl'   => function_exists('curl_init'),
        'config' => is_file(__DIR__ . '/config.php'),
    ), array('X-Proxy-Status' => 'PING'));
}

/* ---- Solo desde nuestro propio sitio ---- */
function origen_valido() {
    $sfs = isset($_SERVER['HTTP_SEC_FETCH_SITE']) ? $_SERVER['HTTP_SEC_FETCH_SITE'] : '';
    if ($sfs === 'same-origin') {
        return true;
    }
    $mi_host = isset($_SERVER['HTTP_HOST']) ? strtolower(preg_replace('/:\d+$/', '', $_SERVER['HTTP_HOST'])) : '';
    foreach (array('HTTP_REFERER', 'HTTP_ORIGIN') as $h) {
        if (!empty($_SERVER[$h])) {
            $host = parse_url($_SERVER[$h], PHP_URL_HOST);
            if ($host) {
                $host = strtolower($host);
                if ($host === HOST_OK || $host === $mi_host || substr($host, -strlen('.' . HOST_OK)) === '.' . HOST_OK) {
                    return true;
                }
            }
        }
    }
    return false;
}
if (!origen_valido()) {
    error_json(403, 'Origen no permitido', 'proxy.php solo responde a peticiones desde ' . HOST_OK, '');
}

if (!function_exists('curl_init')) {
    error_json(500, 'cURL no esta disponible en este servidor', 'Activa la extension cURL de PHP en Hostinger', '');
}

/* ---- Clave: config.php inyectado en el deploy; respaldo ?key= ---- */
$key = '';
$cfg = __DIR__ . '/config.php';
if (is_file($cfg)) {
    $c = include $cfg;
    if (is_array($c) && !empty($c['odds_key'])) {
        $key = (string)$c['odds_key'];
    }
}
if ($key === '' && isset($_GET['key'])) {
    $key = (string)$_GET['key'];
}
$key = preg_replace('/[^a-zA-Z0-9]/', '', $key);
if ($key === '') {
    error_json(400, 'Falta la API Key', 'No existe config.php en el servidor (revisa el secreto ODDS_API_KEY y el workflow) ni se envio ?key=', '');
}

/* ---- Cache en archivo ---- */
function ruta_cache($key) {
    $dir = sys_get_temp_dir();
    if (!is_dir($dir) || !is_writable($dir)) {
        $dir = __DIR__;
    }
    return rtrim($dir, '/\\') . '/radar_odds_' . substr(hash('sha256', $key), 0, 16) . '.json';
}
function leer_cache($archivo) {
    if (!is_file($archivo)) {
        return null;
    }
    $j = json_decode((string)@file_get_contents($archivo), true);
    return (is_array($j) && isset($j['ts'], $j['body'])) ? $j : null;
}
function servir($c, $estado, $ahora, $aviso = '') {
    salir(200, $c['body'], array(
        'X-Quota-Remaining' => isset($c['quota']) && $c['quota'] !== null ? $c['quota'] : 'N/A',
        'X-Quota-Used'      => isset($c['used']) ? $c['used'] : null,
        'X-Cache'           => $estado,
        'X-Cache-Age'       => (string)max(0, $ahora - (int)$c['ts']),
        'X-Proxy-Status'    => 'OK',
        'X-Proxy-Warning'   => $aviso,
    ));
}

$ahora   = time();
$archivo = ruta_cache($key);
$cache   = leer_cache($archivo);

if ($cache && ($ahora - (int)$cache['ts']) < CACHE_TTL) {
    servir($cache, 'HIT', $ahora);
}

if ($cache && isset($cache['quota']) && is_numeric($cache['quota']) && (float)$cache['quota'] < RESERVA
    && ($ahora - (int)$cache['ts']) < REINTENTO_MIN) {
    servir($cache, 'STALE', $ahora, 'Creditos casi agotados (' . $cache['quota'] . '): se omite la consulta a The Odds API');
}

/* ---- Consulta a The Odds API ---- */
$url = API_BASE . '?apiKey=' . $key . '&regions=eu,uk,us&markets=h2h&oddsFormat=decimal';
$cab = array();
$ch  = curl_init($url);
curl_setopt_array($ch, array(
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_FOLLOWLOCATION => true,
    CURLOPT_MAXREDIRS      => 3,
    CURLOPT_CONNECTTIMEOUT => 10,
    CURLOPT_TIMEOUT        => 25,
    CURLOPT_ENCODING       => '',
    CURLOPT_USERAGENT      => 'Mozilla/5.0 (compatible; RadarArbitrajeChile/4.0; +https://' . HOST_OK . '/apuestas/)',
    CURLOPT_HTTPHEADER     => array('Accept: application/json'),
    CURLOPT_HEADERFUNCTION => function ($ch, $linea) use (&$cab) {
        $len = strlen($linea);
        $p = explode(':', $linea, 2);
        if (count($p) === 2) {
            $cab[strtolower(trim($p[0]))] = trim($p[1]);
        }
        return $len;
    },
));
$body  = curl_exec($ch);
$errno = curl_errno($ch);
$err   = curl_error($ch);
$http  = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);

$cuota  = isset($cab['x-requests-remaining']) ? $cab['x-requests-remaining'] : null;
$usados = isset($cab['x-requests-used']) ? $cab['x-requests-used'] : null;

/* Fallo de red / 5xx / 429: si hay cache reciente se sirve marcada como STALE */
function servir_o_error($cache, $ahora, $http, $mensaje, $detalle, $key, $cuota, $usados) {
    if ($cache && ($ahora - (int)$cache['ts']) < STALE_MAX) {
        servir($cache, 'STALE', $ahora, $mensaje);
    }
    error_json($http, $mensaje, $detalle, $key, $cuota, $usados);
}

if ($body === false || $errno !== 0) {
    servir_o_error($cache, $ahora, 502, 'No se pudo contactar a The Odds API desde el servidor',
        'cURL (' . $errno . '): ' . $err, $key, $cuota, $usados);
}

if ($http !== 200) {
    $msg = '';
    $j = json_decode($body, true);
    if (is_array($j) && isset($j['message'])) {
        $msg = (string)$j['message'];
    } else {
        $msg = substr(trim(strip_tags((string)$body)), 0, 160);
    }
    if ($http === 429 || $http >= 500) {
        servir_o_error($cache, $ahora, ($http >= 500 ? 502 : 429), 'The Odds API respondio HTTP ' . $http, $msg, $key, $cuota, $usados);
    }
    $pasa = in_array($http, array(400, 401, 403, 404, 422), true) ? $http : 502;
    error_json($pasa, 'The Odds API respondio HTTP ' . $http, $msg, $key, $cuota, $usados);
}

$datos = json_decode($body, true);
if (!is_array($datos)) {
    servir_o_error($cache, $ahora, 502, 'Respuesta vacia o no JSON de The Odds API',
        'HTTP 200 con ' . strlen((string)$body) . ' bytes', $key, $cuota, $usados);
}

/* ---- OK: guardar cache y responder ---- */
$registro = array('ts' => $ahora, 'quota' => $cuota, 'used' => $usados, 'body' => $body);
@file_put_contents($archivo, json_encode($registro), LOCK_EX);
servir($registro, 'MISS', $ahora);
