"""Velocity mínimo e máximo nas notas JÁ GRAVADAS do MIDI (tecla V).

Parte pura (sem wx): tudo que decide o que muda fica aqui para poder ser testado
sem abrir janela. O diálogo está em mhs_dialogs.VelocityTrechoDialog.

Duas formas de ajustar (o Michel escolhe na janela):

* PROPORCIONAL (padrão): a nota mais fraca do trecho passa a valer o Velocity
  Mínimo, a mais forte passa a valer o Velocity Máximo e as do meio se ajustam
  proporcionalmente entre as duas.
* SÓ LIMITAR: o que passa do Máximo desce para o Máximo e o que está abaixo do
  Mínimo sobe para o Mínimo; o que já está dentro da faixa não muda.

Mexe só no Velocity do note on (o note off fica como está), só nos canais
selecionados e só dentro do trecho marcado com I e O (sem trecho, a música toda),
igual ao Humanizar.
"""

import math

MODO_PROPORCIONAL = 0
MODO_LIMITAR = 1

NOMES_DOS_MODOS = [
    "Proporcional (o mais fraco vira o mínimo, o mais forte vira o máximo)",
    "Só limitar (corta acima do máximo e levanta abaixo do mínimo)",
]


def eh_nota_on(msg):
    return msg.type == 'note_on' and msg.velocity > 0


def eh_nota_off(msg):
    return msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0)


def _limitar(valor, minimo, maximo):
    return max(minimo, min(maximo, valor))


def alvo_do_trecho(seq):
    """(canais, tick_inicial, tick_final) que o Humanizar também usaria: canais selecionados
    (ou o canal atual) e o trecho I/O, ou a música toda quando não há trecho."""
    canais = set(getattr(seq, 'canais_selecionados', None) or ())
    if not canais:
        canais = {seq.canal_atual}
    t_ini, t_fim = seq.get_selection_bounds()
    tick_ini = seq.get_tick_at_sec(t_ini) if t_ini != float('inf') else 0
    tick_fim = seq.get_tick_at_sec(t_fim) if t_fim != float('inf') else float('inf')
    return canais, tick_ini, tick_fim


def faixa_de_velocity(tracks, canais, tick_ini, tick_fim):
    """(menor, maior, quantidade) dos Velocity dos note on dos canais dentro de [tick_ini, tick_fim).
    Sem nenhuma nota: (None, None, 0)."""
    menor = maior = None
    quantidade = 0
    for track in tracks:
        t = 0
        for msg in track:
            t += msg.time
            if getattr(msg, 'channel', None) in canais and eh_nota_on(msg) and tick_ini <= t < tick_fim:
                v = msg.velocity
                quantidade += 1
                if menor is None or v < menor:
                    menor = v
                if maior is None or v > maior:
                    maior = v
    return menor, maior, quantidade


def nova_velocity(v, atual_min, atual_max, vel_min, vel_max, modo=MODO_PROPORCIONAL):
    """Velocity novo de uma nota que valia v. atual_min/atual_max = menor e maior Velocity do trecho."""
    if vel_min > vel_max:
        vel_min, vel_max = vel_max, vel_min
    if modo == MODO_PROPORCIONAL and atual_max is not None and atual_max > atual_min:
        x = vel_min + (v - atual_min) * (vel_max - vel_min) / float(atual_max - atual_min)
        novo = int(math.floor(x + 0.5))
    else:
        # Só limitar, ou todas as notas com o mesmo Velocity (não há proporção a fazer).
        novo = v
    return _limitar(_limitar(novo, vel_min, vel_max), 1, 127)


def aplicar_velocity(tracks, canais, tick_ini, tick_fim, vel_min, vel_max, modo=MODO_PROPORCIONAL):
    """Devolve (novas_tracks, quantidade, (menor_novo, maior_novo)). Não mexe nas tracks de entrada."""
    import mido
    atual_min, atual_max, _ = faixa_de_velocity(tracks, canais, tick_ini, tick_fim)
    novas = []
    quantidade = 0
    menor_novo = maior_novo = None
    for track in tracks:
        nova = mido.MidiTrack()
        t = 0
        for msg in track:
            t += msg.time
            if (atual_min is not None and getattr(msg, 'channel', None) in canais
                    and eh_nota_on(msg) and tick_ini <= t < tick_fim):
                v = nova_velocity(msg.velocity, atual_min, atual_max, vel_min, vel_max, modo)
                nova.append(msg.copy(velocity=v))
                quantidade += 1
                if menor_novo is None or v < menor_novo:
                    menor_novo = v
                if maior_novo is None or v > maior_novo:
                    maior_novo = v
            else:
                nova.append(msg.copy())
        novas.append(nova)
    return novas, quantidade, (menor_novo, maior_novo)


def eventos_de_preview(tracks, canais, tick_ini, tick_fim, segundos_do_tick):
    """[(segundos, msg)] ordenado: os note on do trecho e os note off que fecham essas mesmas notas,
    para o preview (Espaço) tocar o trecho com o Velocity novo. segundos_do_tick converte tick em segundos."""
    eventos = []
    for track in tracks:
        t = 0
        abertas = {}
        for msg in track:
            t += msg.time
            ch = getattr(msg, 'channel', None)
            if ch not in canais:
                continue
            if eh_nota_on(msg):
                if tick_ini <= t < tick_fim:
                    abertas[(ch, msg.note)] = abertas.get((ch, msg.note), 0) + 1
                    eventos.append((t, 1, msg))
            elif eh_nota_off(msg):
                chave = (ch, getattr(msg, 'note', None))
                if abertas.get(chave, 0) > 0:
                    abertas[chave] -= 1
                    eventos.append((t, 0, msg))
    # No mesmo tick o note off vem antes do note on, para não cortar a nota seguinte.
    eventos.sort(key=lambda e: (e[0], e[1]))
    return [(segundos_do_tick(t), m) for t, _, m in eventos]
