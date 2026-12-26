import argparse, json, sys
from .app import Jarvis


def main():
    ap = argparse.ArgumentParser(prog="jarvis")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="avvia dashboard e API")
    sub.add_parser("plugins", help="stato dei plugin")
    e = sub.add_parser("enable"); e.add_argument("name")
    d = sub.add_parser("disable"); d.add_argument("name")
    i = sub.add_parser("install-deps"); i.add_argument("name")
    ip = sub.add_parser("install-plugin", help="installa un plugin .py (es. la tua domotica)"); ip.add_argument("file")
    a = sub.add_parser("ask"); a.add_argument("text", nargs="+")
    r = sub.add_parser("run", help="esegue un workflow"); r.add_argument("name")
    dg = sub.add_parser("diagnostics"); dg.add_argument("--apis", action="store_true"); dg.add_argument("--tests", action="store_true")
    sub.add_parser("alexa-info", help="mostra URL/percorso dell'endpoint Alexa e i dati da inserire nella skill")
    am = sub.add_parser("alexa-model", help="genera il modello di interazione Alexa con i nomi dei dispositivi")
    am.add_argument("--out", default="alexa/interaction_model_it.json")
    sub.add_parser("enable-all", help="abilita tutti i plugin con dipendenze soddisfatte")
    args = ap.parse_args(); j = Jarvis()
    if args.cmd == "serve":
        from .server import serve; serve(j)
    elif args.cmd == "plugins":
        for p in j.manager.status():
            h = p.get("health", {}); flag = "ON " if p.get("enabled") else "off"
            note = p.get("error") or ("OK" if h.get("ok") else f"manca: {h.get('missing_keys', [])} {h.get('missing_python', [])}")
            print(f"[{flag}] {p['name']:<18} {note}")
    elif args.cmd == "enable": print(j.manager.enable(args.name))
    elif args.cmd == "disable": j.manager.disable(args.name)
    elif args.cmd == "install-deps": print(j.manager.install_dependencies(args.name))
    elif args.cmd == "install-plugin": print(j.manager.install_plugin(args.file))
    elif args.cmd == "ask": print(j.brain.ask(" ".join(args.text), "cli"))
    elif args.cmd == "run":
        run = j.autopilot.run(args.name, background=False); print(json.dumps(run.to_dict(), indent=2, ensure_ascii=False, default=str))
    elif args.cmd == "diagnostics":
        from .diagnostics import run_diagnostics
        rep = run_diagnostics(j.manager, args.apis, args.tests); print(json.dumps(rep, indent=2, ensure_ascii=False))
    elif args.cmd == "alexa-info":
        from .alexa import get_secret
        print(f"Percorso endpoint: /alexa/{get_secret(j)}")
        print(f"Porta locale: {j.config.get('alexa', 'port', 8788)}")
    elif args.cmd == "alexa-model":
        from .alexa import build_interaction_model
        names, scenes = [], []
        try:
            sh = j.manager.plugins["smart_home"]
            for d in sh.devices_view()["devices"]:
                if d["enabled"] and d["domain"] in ("light", "switch", "input_boolean", "cover", "climate"):
                    names += [d["name"]]
                    if d["room"] and d["room"].lower() not in d["name"].lower():
                        names.append(f"{d['name']} {d['room']}")
            scenes = [w.get("description") or w["name"] for w in j.autopilot.list_workflows()
                      if w["name"].startswith("casa_")]
        except Exception as ex:
            print("Attenzione: uso nomi di esempio:", ex)
        import os
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        model = build_interaction_model(names, scenes)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(model, f, ensure_ascii=False, indent=1)
        print(f"Modello scritto in {args.out}")
    elif args.cmd == "enable-all":
        for n in list(j.manager.plugins):
            try: j.manager.enable(n); print("ON ", n)
            except Exception as ex: print("--", n, ex)


if __name__ == "__main__":
    main()
