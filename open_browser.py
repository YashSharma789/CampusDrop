import urllib.request, time, webbrowser

for _ in range(25):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/api/config", timeout=1):
            webbrowser.open("http://127.0.0.1:8000")
        break
    except OSError:
        time.sleep(0.5)
