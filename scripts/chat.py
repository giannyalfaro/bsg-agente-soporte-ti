"""Interfaz de línea de comandos del agente. Uso: python scripts/chat.py [small|large|small-first]"""
import json
import sys
import urllib.error
import urllib.request

URL = "http://127.0.0.1:8000/chat"


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "small-first"
    print(f"Agente de soporte TI (modo {mode}). Escribe 'salir' para terminar.\n")
    while True:
        try:
            message = input("Tú > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not message or message.lower() == "salir":
            break
        req = urllib.request.Request(URL, data=json.dumps({"message": message, "mode": mode}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                out = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            print(f"Error {exc.code}: {exc.read().decode()}\n")
            continue
        print(f"\nAgente > {out['answer']}\n")
        for call in out["tool_calls"]:
            estado = "ok" if call["ok"] else f"error {call['error_code']}"
            print(f"   tool {call['tool']}: {estado} ({call['latency_ms']} ms)")
        print(f"   pasos={out['steps']}  modelo={out['model_final']}  escaló={out['escalated']}  "
              f"costo=${out['cost_usd']:.6f}  latencia={out['latency_ms']} ms  traza={out['trace_id']}\n")


if __name__ == "__main__":
    main()
