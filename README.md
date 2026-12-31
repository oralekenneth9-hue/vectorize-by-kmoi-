# Image to Alight Motion XML

1. Install: `pip install -r requirements.txt`
2. Set credentials (from your Vectorizer.AI account):
   - macOS/Linux: `export VECTORIZER_API_ID=... VECTORIZER_API_SECRET=...`
   - Windows (PowerShell): `$env:VECTORIZER_API_ID="..."; $env:VECTORIZER_API_SECRET="..."`
3. Run: `python app.py`, then open http://127.0.0.1:5000

Files:
- `app.py`: Flask server; calls Vectorizer.AI with your secret kept on the server.
- `am_converter.py`: SVG to Alight Motion XML. Edit `build_project()` to match your for_tracing_.xml export.
- `templates/index.html`: the upload page.
