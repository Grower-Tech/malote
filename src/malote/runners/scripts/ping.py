"""Manda _NET_WM_PING às janelas visíveis e espera a resposta (o "não está respondendo" do GNOME).

uso: python3 ping.py TIMEOUT
saída: 0 todas responderam; 1 alguma não respondeu; 3 nada para testar (sem python-xlib ou sem janela com ping)
"""
import sys
import time

try:
    from Xlib import X, display, protocol
    from Xlib.error import XError
except ImportError:
    print("malote: python3-xlib ausente, congelamento não verificado")
    sys.exit(3)


def pingable(d, root, ping, protocols_atom):
    found = []

    def walk(w):
        try:
            children = w.query_tree().children
        except XError:
            return
        for c in children:
            try:
                viewable = c.get_attributes().map_state == X.IsViewable
                protos = c.get_wm_protocols() or []
            except XError:
                continue
            if viewable and ping in protos:
                found.append(c)
            walk(c)

    walk(root)
    return found


def name_of(w):
    try:
        return w.get_wm_name() or hex(w.id)
    except XError:
        return hex(w.id)


def main():
    timeout = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    d = display.Display()
    root = d.screen().root
    ping = d.intern_atom("_NET_WM_PING")
    protocols_atom = d.intern_atom("WM_PROTOCOLS")
    wins = pingable(d, root, ping, protocols_atom)
    if not wins:
        print("malote: nenhuma janela com _NET_WM_PING, congelamento não verificado")
        return 3

    # a resposta vem como ClientMessage para a raiz
    root.change_attributes(event_mask=X.SubstructureNotifyMask)
    pending = {}
    for i, w in enumerate(wins):
        stamp = 1000 + i
        ev = protocol.event.ClientMessage(window=w, client_type=protocols_atom, data=(32, [ping, stamp, w.id, 0, 0]))
        w.send_event(ev, event_mask=X.NoEventMask)
        pending[stamp] = w
    d.flush()

    deadline = time.monotonic() + timeout
    while pending and time.monotonic() < deadline:
        while d.pending_events():
            e = d.next_event()
            if e.type == X.ClientMessage and e.client_type == protocols_atom:
                data = e.data[1]
                if data[0] == ping:
                    pending.pop(data[1], None)
        time.sleep(0.05)

    if pending:
        names = ", ".join(str(name_of(w)) for w in pending.values())
        print(f"malote: sem resposta ao _NET_WM_PING em {timeout:g}s: {names}")
        return 1
    print(f"malote: {len(wins)} janela(s) responderam ao _NET_WM_PING")
    return 0


sys.exit(main())
