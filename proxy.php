<?php
header("Content-Type: application/json; charset=UTF-8");
$key = isset($_GET['key']) ? preg_replace('/[^a-zA-Z0-9]/', '', $_GET['key']) : '';
if (!$key) {
    http_response_code(400);
    echo json_encode(["error" => "Falta API Key"]);
    exit;
}
$url = "https://the-odds-api.com{$key}&regions=eu,uk,us&markets=h2h&oddsFormat=decimal";
$ch = curl_init($url);
curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
curl_setopt($ch, CURLOPT_TIMEOUT, 20);
curl_setopt($ch, CURLOPT_USERAGENT, "Mozilla/5.0");
$response = curl_exec($ch);
$httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);
http_response_code($httpCode ?: 500);
echo $response ?: json_encode(["error" => "Respuesta vacia del proveedor"]);
?>
