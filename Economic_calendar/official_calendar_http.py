"""Read official publisher calendars with a standard Node fetch fallback."""
import subprocess
import requests

def fetch_official_text(url):
    try:
        response = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        return response.text
    except requests.RequestException:
        result = subprocess.run(
            ["node", "-e", "fetch(process.argv[1],{signal:AbortSignal.timeout(20000)}).then(async r=>{if(!r.ok)throw Error('HTTP '+r.status);process.stdout.write(await r.text())}).catch(e=>{console.error(e.message);process.exitCode=1})", url],
            capture_output=True, text=True, encoding="utf-8", timeout=25, check=True)
        return result.stdout
