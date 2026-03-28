import pychrome
import json

browser = pychrome.Browser(url="http://127.0.0.1:9222")

tab = browser.new_tab()
tab.start()
tab.Network.enable()

# Aller sur X pour forcer les cookies à être chargés
tab.Page.navigate(url="https://x.com")
tab.wait(3)

# Récupérer cookies
cookies = tab.Network.getCookies()["cookies"]

x_cookies = [
    {
        "name": c["name"],
        "value": c["value"],
        "domain": c["domain"],
    }
    for c in cookies
    if "x.com" in c["domain"]
]

# Sauvegarde JSON
with open("../x_cookies.json", "w", encoding="utf-8") as f:
    json.dump(x_cookies, f, indent=2)

print("Cookies refresh OK:", len(x_cookies))
print("x_cookies:")
print(json.dumps(x_cookies, indent=2))

tab.stop()
browser.close_tab(tab)
