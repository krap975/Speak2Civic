"""Local-only simulated portal documents. No form sends data anywhere."""

DEMO_ROOT = "https://demo.speak2civic.invalid"
DEMO_HOME = f"{DEMO_ROOT}/"
DEMO_SERVICES = f"{DEMO_ROOT}/services"
DEMO_SIGNIN = f"{DEMO_ROOT}/sign-in"

_BANNER = "<header><strong>SIMULATED GOVERNMENT PORTAL · FOR PRACTICE ONLY</strong></header>"

DOCUMENTS = {
    DEMO_HOME: f"""{_BANNER}<main><h1>Speak2Civic practice portal</h1>
    <p>Explore a fictional public service and practice taking private control.</p>
    <a href="{DEMO_SERVICES}">Practice services directory</a></main>""",
    DEMO_SERVICES: f"""{_BANNER}<main><h1>Practice services directory</h1>
    <p>Practice checking the status of a fictional service request.</p>
    <a href="{DEMO_SIGNIN}">Practice sign-in</a></main>""",
    DEMO_SIGNIN: f"""{_BANNER}<main><h1>Practice sign-in</h1>
    <p>Take private control and use the dummy details shown there.</p>
    <label>Demo passphrase <input type="password" disabled></label></main>""",
}

PRIVATE_SIGNIN = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; form-action 'none'">
<title>Speak2Civic private practice</title>
<style>
body {{font: 20px system-ui; background: #f5f5ee; color: #23372b; padding: 40px}}
main {{max-width: 680px; margin: 35px auto; background: white; padding: 30px}}
input,button {{font: inherit; display: block; margin: 12px 0; padding: 10px}}
</style>
{_BANNER}<main><h1>Private practice sign-in</h1>
<p>Use only the dummy passphrase <strong>practice-demo</strong>. Nothing leaves this page.</p>
<label>Demo passphrase <input id="phrase" type="password" autocomplete="off"></label>
<button id="check" type="button">Check dummy passphrase</button>
<p id="result" role="status"></p>
</main><script>
const phrase = document.getElementById('phrase');
document.getElementById('check').onclick = () => {{
    document.getElementById('result').textContent = phrase.value === 'practice-demo'
        ? 'Practice sign-in complete. You may now select Resume in Speak2Civic.'
        : 'Use the dummy passphrase shown above.';
    phrase.value = '';
}};
</script></html>"""
