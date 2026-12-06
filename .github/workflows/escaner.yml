name: Escaner Arbitraje y Despliegue Hostinger

on:
  schedule:
    - cron: '0 13,15,17,19,21,23,1 * * *'
  workflow_dispatch:

permissions:
  contents: write

jobs:
  escanear-y-publicar:
    runs-on: ubuntu-latest
    steps:
      - name: Descargar repositorio
        uses: actions/checkout@v4

      - name: Configurar Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Instalar dependencias
        run: pip install requests

      - name: Ejecutar escaner de cuotas
        env:
          ODDS_API_KEY: ${{ secrets.ODDS_API_KEY }}
        run: python escaner.py

      - name: Guardar reporte en GitHub
        run: |
          git config user.name "Radar Arbitraje Bot"
          git config user.email "bot@carlosvergaradelrio.online"
          git add oportunidades.json
          git diff --quiet && git diff --staged --quiet || (git commit -m "Actualiza oportunidades" && git push)

      - name: Preparar carpeta de despliegue
        run: |
          mkdir -p dist
          cp index.html dist/
          cp oportunidades.json dist/

      - name: Publicar en carlosvergaradelrio.online/apuestas
        uses: SamKirkland/FTP-Deploy-Action@v4.3.5
        with:
          server: ${{ secrets.HOSTINGER_FTP_SERVER }}
          username: ${{ secrets.HOSTINGER_FTP_USER }}
          password: ${{ secrets.HOSTINGER_FTP_PASS }}
          local-dir: ./dist/
          server-dir: /apuestas/
