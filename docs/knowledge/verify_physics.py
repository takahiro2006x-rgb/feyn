"""physics.md の「結果」を検算する。式を解き直すか、運動を数値で追いかけて、書いた式と比べる。

使い方: py docs/knowledge/verify_physics.py   （sympy・numpy・scipy が必要）
"""
import math

import numpy as np
import sympy as sp
from scipy.integrate import quad, solve_ivp
from scipy.optimize import brentq

CHECKS = {}
G = 9.8


def check(name):
    def add(fn):
        CHECKS[name] = fn
        return fn
    return add


def near(a, b, rel=1e-4):
    assert math.isclose(a, b, rel_tol=rel, abs_tol=1e-9), (a, b)


def same(a, b):
    assert sp.simplify(a - b) == 0, (a, b)


def fly(f, y0, t, event=None, step=1e-3):
    if event is not None:
        event.terminal = True
    return solve_ivp(f, (0, t), y0, rtol=1e-10, atol=1e-12, events=event, max_step=step)


@check('P01')
def _():
    v, th = 20.0, math.radians(35)
    hit = lambda t, s: s[1] if t > 1e-6 else 1.0
    r = fly(lambda t, s: [s[2], s[3], 0, -G], [0, 0, v * math.cos(th), v * math.sin(th)], 10, hit)
    near(r.y[0, -1], v**2 * math.sin(2 * th) / G)
    x, y = r.y[0, 500], r.y[1, 500]
    near(y, x * math.tan(th) - G * x**2 / (2 * v**2 * math.cos(th)**2))


@check('P02')
def _():
    L, h = 12.0, 5.0
    vmin = math.sqrt(G * (L**2 + h**2) / (2 * h))
    for v in (vmin * 1.001, vmin * 0.999):
        t = L / (v * L / math.hypot(L, h))
        bullet, target = v * h / math.hypot(L, h) * t - G * t * t / 2, h - G * t * t / 2
        near(bullet + 100, target + 100)
        assert (target > 0) == (v > vmin)


@check('P03')
def _():
    a, v = math.radians(25), 15.0
    b = math.atan(1 / (2 * math.tan(a)))
    t = 2 * v * math.sin(b) / (G * math.cos(a))
    near(v * math.sin(b) * t + 1, G * math.cos(a) * t * t / 2 + 1)   # 垂直方向の座標が0に戻る
    near(v * math.cos(b) + 1, G * math.sin(a) * t + 1)               # 斜面に沿う速さが0＝垂直に当たる


@check('P04')
def _():
    M, m, F, mu, k = sp.symbols('M m F mu k', positive=True)
    a = F / (M + m)
    same(sp.solve(sp.Eq(m * a, mu * m * sp.Symbol('g')), F)[0], mu * (M + m) * sp.Symbol('g'))
    g = sp.Symbol('g')
    am, aM = sp.symbols('am aM')
    s = sp.solve([m * am - k * m * g, M * aM - (F - k * m * g)], [am, aM])
    same(s[am], k * g); same(s[aM], (F - k * m * g) / M)


@check('P05')
def _():
    m1, m2, g = sp.symbols('m1 m2 g', positive=True)
    a, T = sp.symbols('a T')
    s = sp.solve([m1 * g - 2 * T - m1 * a, T - m2 * g - m2 * 2 * a], [a, T])
    same(s[a], (m1 - 2 * m2) * g / (m1 + 4 * m2))


@check('P06')
def _():
    m, g, L, th, R = sp.symbols('m g L theta R', positive=True)
    wall = sp.solve(R * L * sp.sin(th) - m * g * L / 2 * sp.cos(th), R)[0]
    same(wall, m * g / (2 * sp.tan(th)))
    mu = sp.Symbol('mu', positive=True)
    same(sp.solve(1 / (2 * sp.Symbol('x', positive=True)) - mu, sp.Symbol('x', positive=True))[0], 1 / (2 * mu))


@check('P07')
def _():
    m, V, rho, g, W, T, N = sp.symbols('m V rho g W T N')
    s = sp.solve([T + rho * V * g - m * g, N + T - W - m * g], [T, N])   # 物体だけ・全体のつり合い
    same(m * g - s[T], rho * V * g); same(s[N] - W, rho * V * g)


@check('P08')
def _():
    m1, m2, v, e = sp.symbols('m1 m2 v e', positive=True)
    a, b = sp.symbols('a b')
    s = sp.solve([m1 * a + m2 * b - m1 * v, b - a - e * v], [a, b])
    same(s[a], (m1 - e * m2) / (m1 + m2) * v); same(s[b], (1 + e) * m1 / (m1 + m2) * v)
    lost = m1 * v**2 / 2 - m1 * s[a]**2 / 2 - m2 * s[b]**2 / 2
    same(lost, (1 - e**2) / 2 * m1 * m2 / (m1 + m2) * v**2)


@check('P09')
def _():
    m, M, g, h = sp.symbols('m M g h', positive=True)
    v = sp.sqrt(2 * M * g * h / (M + m)); V = m / M * v
    same(m * v - M * V, 0); same(m * v**2 / 2 + M * V**2 / 2, m * g * h)


@check('P10')
def _():
    m, M, k = 1.0, 3.0, 0.3
    v0 = 4.0
    stop = lambda t, s: s[1] - s[3]
    r = fly(lambda t, s: [s[1], -k * G, s[3], k * m * G / M], [0, v0, 0, 0], 10, stop)
    near(r.y[1, -1], m * v0 / (M + m)); near(r.y[0, -1] - r.y[2, -1], M * v0**2 / (2 * k * G * (M + m)))


@check('P11')
def _():
    m, l, v0 = 0.5, 0.8, 7.0
    r = fly(lambda t, s: [s[1], -G / l * math.sin(s[0])], [0, v0 / l], 0.3)
    th, w = r.y[0, -1], r.y[1, -1]
    near(m * l * w * w + m * G * math.cos(th), m * v0**2 / l + m * G * (3 * math.cos(th) - 2))
    vb = math.sqrt(5 * G * l)
    near(m * vb**2 / l + m * G * (3 * math.cos(math.pi) - 2) + 1, 1)       # ちょうど最高点で張力0
    c = brentq(lambda c: G * c - 2 * G * (1 - c), 0, 1); near(c, 2 / 3)      # 球面から離れる角


@check('P12')
def _():
    l, th = 1.2, math.radians(40)
    w = math.sqrt(G / (l * math.cos(th)))
    T = G / math.cos(th)
    near(T * math.sin(th), l * math.sin(th) * w * w)
    near(2 * math.pi / w, 2 * math.pi * math.sqrt(l * math.cos(th) / G))


@check('P13')
def _():
    m, k = 0.4, 25.0
    back = lambda t, s: s[1] if t > 0.05 else 1.0
    r = fly(lambda t, s: [s[1], G - k / m * s[0]], [0, 0], 5, back)
    near(2 * r.t[-1], 2 * math.pi * math.sqrt(m / k)); near(r.y[0, -1] / 2, m * G / k)
    near(max(r.y[1]), G * math.sqrt(m / k), 1e-3)


@check('P14')
def _():
    a, b, k, v0 = 1.0, 2.5, 40.0, 3.0
    r = fly(lambda t, s: [s[1], k / a * (s[2] - s[0]), s[3], -k / b * (s[2] - s[0])], [0, v0, 0, 0], 1.2)
    gap = r.y[2] - r.y[0]
    near(-gap.min(), v0 * math.sqrt(a * b / ((a + b) * k)), 1e-3)
    w = math.sqrt(k * (a + b) / (a * b))
    i = 700; near(gap[i], -v0 / w * math.sin(w * r.t[i]), 1e-5)
    j = int(np.argmin(gap)); assert abs(r.y[1, j] - r.y[3, j]) < 0.02      # 最も縮むとき同じ速度


@check('P15')
def _():
    l, a = 1.0, 3.0
    g2, c = math.hypot(G, a), math.atan(a / G)
    amp = 0.01
    back = lambda t, s: s[1] if t > 0.05 else -1.0
    r = fly(lambda t, s: [s[1], (-G * math.sin(s[0]) + a * math.cos(s[0])) / l], [c + amp, 0], 5, back)
    near(2 * r.t[-1], 2 * math.pi * math.sqrt(l / g2), 1e-4); near((r.y[0, -1] + c + amp) / 2, c, 1e-4)


@check('P16')
def _():
    S, m, rho = 0.01, 2.0, 1000.0
    d = m / (rho * S)
    back = lambda t, s: s[1] if t > 0.05 else -1.0
    r = fly(lambda t, s: [s[1], G - rho * S * G * s[0] / m], [d + 0.03, 0], 5, back)   # s[0]=沈んだ深さ
    near(2 * r.t[-1], 2 * math.pi * math.sqrt(m / (rho * S * G))); near(2 * r.t[-1], 2 * math.pi * math.sqrt(d / G))


@check('P17')
def _():
    M, m, k = 0.5, 1.5, 100.0
    x0 = (M + m) * G / k
    # x=自然の長さからの縮み。一緒に動くときの抗力 N = m(g + 加速度(上向き))
    normal = lambda x: m * (G + (k * x - (M + m) * G) / (M + m))
    near(normal(0) + 1, 1); near(normal(x0), m * G)
    assert normal(-0.01) < 0


@check('P18')
def _():
    m, k, mu, k2, V = 1.0, 50.0, 0.5, 0.3, 0.6
    x1 = mu * m * G / k
    same_v = lambda t, s: s[1] - V if t > 1e-3 else -1.0
    r = fly(lambda t, s: [s[1], (k2 * m * G - k * s[0]) / m], [x1, V], 5, same_v)
    near(r.y[0, -1], (2 * k2 - mu) * m * G / k, 1e-3)
    assert r.y[1].max() <= V + 1e-6                                     # ずっとベルトより遅い＝摩擦の向きは同じ
    near((r.y[0].max() + r.y[0].min()) / 2, k2 * m * G / k, 1e-3)


@check('P19')
def _():
    g, R, day = 9.8, 6.37e6, 86164.0
    r = (g * R * R * day**2 / (4 * math.pi**2)) ** (1 / 3)
    near(r, 4.2e7, 0.01)
    v = math.sqrt(g * R * R / r); near(2 * math.pi * r / v, day)


@check('P20')
def _():
    GM, a, b, v = sp.symbols('GM r1 r2 v', positive=True)
    s = [x for x in sp.solve(v**2 / 2 - GM / a - ((a * v / b)**2 / 2 - GM / b), v)]
    same(sp.simplify(s[0]**2 - 2 * GM * b / (a * (a + b))), 0)
    r = fly(lambda t, s: [s[2], s[3], -s[0] / math.hypot(*s[:2])**3, -s[1] / math.hypot(*s[:2])**3],
            [1, 0, 0, math.sqrt(2 * 3 / (1 * 4))], 9, step=1e-2)
    near(np.hypot(r.y[0], r.y[1]).max(), 3, 1e-3)


@check('P21')
def _():
    R = 6.37e6
    back = lambda t, s: s[1] if t > 10 else -1.0
    r = fly(lambda t, s: [s[1], -G / R * s[0]], [R, 0], 4000, back, step=10)
    T = 2 * r.t[-1]; near(T, 2 * math.pi * math.sqrt(R / G)); near(T / 60, 84.4, 0.005)


@check('P22')
def _():
    p0, S, k, x = sp.symbols('p0 S k x', positive=True); s = sp.Symbol('s')
    same(sp.integrate((p0 + k * s / S) * S, (s, 0, x)), p0 * S * x + k * x**2 / 2)
    n, R, dT = sp.symbols('n R dT'); same(sp.Rational(3, 2) * n * R * dT + n * R * dT, sp.Rational(5, 2) * n * R * dT)


@check('P23')
def _():
    pts = [(1, 1), (3, 1), (3, 2), (1, 2), (1, 1)]
    qin = w = 0
    for (p, v), (q, u) in zip(pts, pts[1:]):
        dw = (p + q) / 2 * (u - v); du = 1.5 * (q * u - p * v); w += dw
        qin += max(dw + du, 0)
    near(qin, 21 / 2); near(w, 2); near(w / qin, 4 / 21)


@check('P24')
def _():
    p1, p2, V1, V2, T1, T2, R = sp.symbols('p1 p2 V1 V2 T1 T2 R', positive=True)
    n1, n2 = p1 * V1 / (R * T1), p2 * V2 / (R * T2)
    T = (n1 * T1 + n2 * T2) / (n1 + n2)
    same((n1 + n2) * R * T / (V1 + V2), (p1 * V1 + p2 * V2) / (V1 + V2)); same(T.subs(p2, 0), T1)


@check('P25')
def _():
    rng = np.random.default_rng(1); N, L, m, t = 4000, 1.0, 1.0, 50.0
    v = rng.normal(size=(N, 3)); hits = np.abs(v[:, 0]) * t / (2 * L)
    p = (hits * 2 * m * np.abs(v[:, 0])).sum() / t / L**2
    near(p, N * m * (v**2).sum(1).mean() / 3 / L**3, 0.06)
    P, V, NN, kB, T, K = sp.symbols('P V N kB T K', positive=True)
    same(sp.solve(sp.Eq(2 * NN * K / (3 * V) * V, NN * kB * T), K)[0], sp.Rational(3, 2) * kB * T)


@check('P26')
def _():
    r0, V, M, T0, T = sp.symbols('r0 V M T0 T', positive=True)
    s = sp.solve(sp.Eq(r0 * V, r0 * T0 / T * V + M), T)[0]; same(s, r0 * V * T0 / (r0 * V - M))


@check('P27')
def _():
    p1, V1, V2 = 3.0, 1.0, 2.0
    r = solve_ivp(lambda V, p: [-5 / 3 * p[0] / V], (V1, V2), [p1], rtol=1e-10)   # dU=-pdV から
    p2 = r.y[0, -1]; near(p2 * V2**(5 / 3), p1 * V1**(5 / 3))
    w = quad(lambda V: p1 * (V1 / V)**(5 / 3), V1, V2)[0]; near(w, 1.5 * (p1 * V1 - p2 * V2))
    assert p2 < p1 * V1 / V2 and w < p1 * V1 * math.log(V2 / V1)


@check('P28')
def _():
    m, c, T1, mw, cw, C, T0, T = sp.symbols('m c T1 mw cw C T0 T', positive=True)
    same(sp.solve(sp.Eq(m * c * (T1 - T), (mw * cw + C) * (T - T0)), c)[0], (mw * cw + C) * (T - T0) / (m * (T1 - T)))


@check('P29')
def _():
    t, x, T, L = sp.symbols('t x T lambda', positive=True)
    f = lambda t, x: sp.sin(2 * sp.pi * (t / T - x / L))
    total = f(t, x) - sp.sin(2 * sp.pi * (t / T + x / L))                 # x=0 が固定端
    for n in range(3):
        same(sp.expand_trig(total.subs(x, n * L / 2)), 0)


@check('P30')
def _():
    lam, d = sp.symbols('lam d', positive=True)
    L1, L2 = lam / 4 - d, 3 * lam / 4 - d
    same(2 * (L2 - L1), lam); same((L2 - 3 * L1) / 2, d)
    l, S, rho, n = sp.symbols('l S rho n', positive=True); same(sp.sqrt(S / rho) / (2 * l / n), n / (2 * l) * sp.sqrt(S / rho))


@check('P31')
def _():
    f, V, u = 500.0, 340.0, 20.0                                         # 波の山を1つずつ追いかける
    D = 100.0; back = []
    for i in range(2):
        t0 = i / f; th = (D + V * t0) / (V + u); x = D - u * th; back.append(th + x / V)
    near(1 / (back[1] - back[0]), (V + u) / (V - u) * f, 1e-6); near((V + u) / (V - u) * f - f, 2 * u / (V - u) * f)


@check('P32')
def _():
    d, L, lam = 2e-4, 1.5, 6e-7
    diff = lambda x: math.hypot(L, x + d / 2) - math.hypot(L, x - d / 2)
    near(brentq(lambda x: diff(x) - lam, 0, 0.1), L * lam / d)
    n, t = 1.5, 4e-6                                                      # +側のスリットに膜
    near(brentq(lambda x: diff(x) - (n - 1) * t, 0, 0.1), (n - 1) * t * L / d, 1e-3)


@check('P33')
def _():
    n, d, lam, r = 1.4, 5e-7, 6e-7, math.radians(20)
    # 2本の光の光学距離の差を図形から: 膜の中の往復 − 表面で先に進む分
    path = 2 * n * d / math.cos(r) - 2 * d * math.tan(r) * (n * math.sin(r))
    near(path, 2 * n * d * math.cos(r))


@check('P34')
def _():
    lam, th = 6e-7, 1e-3; x = lambda m: m * lam / 2 / math.tan(th); near(x(5) - x(4), lam / (2 * math.tan(th)))
    R = 2.0; r = math.sqrt(3 * R * lam); near(R - math.sqrt(R * R - r * r), 3 * lam / 2, 1e-4)


@check('P35')
def _():
    d, lam, a = 2e-6, 5e-7, math.radians(10); th = math.asin(lam / d + math.sin(a))
    x = np.arange(200) * d; amp = abs(np.exp(2j * math.pi / lam * x * (math.sin(th) - math.sin(a))).sum()); near(amp, 200, 1e-6)


@check('P36')
def _():
    n1, n2 = 1.50, 1.45; th = math.asin(math.sqrt(n1**2 - n2**2)); inside = math.asin(math.sin(th) / n1)
    near(n1 * math.sin(math.pi / 2 - inside), n2)                          # ちょうど臨界角


@check('P37')
def _():
    D, s = sp.symbols('D s', positive=True); a, b = (D + s) / 2, (D - s) / 2
    same(1 / (1 / a + 1 / b), (D**2 - s**2) / (4 * D))


@check('P38')
def _():
    E = lambda x: 4 / x**2 * (1 if x > 0 else -1) - (1 if x > 1 else -1) / (x - 1)**2
    V = lambda x: 4 / abs(x) - 1 / abs(x - 1)
    assert abs(E(2)) < 1e-12 and abs(V(4 / 5)) < 1e-9 and abs(V(4 / 3)) < 1e-9
    assert all(E(x) > 0 for x in np.linspace(0.01, 0.99, 50)) and all(E(x) < 0 for x in np.linspace(-9, -0.01, 50))


@check('P39')
def _():
    C, V = sp.symbols('C V', positive=True); U = C * V**2 / 2
    Q = C * V; same(Q / (C / 2), 2 * V); same(Q**2 / (2 * (C / 2)) - U, C * V**2 / 2)
    dU = (C / 2) * V**2 / 2 - U; battery = (C / 2 * V - Q) * V
    same(battery, -C * V**2 / 2); same(dU - battery, C * V**2 / 4)


@check('P40')
def _():
    C, e = sp.symbols('C0 e', positive=True)
    same(C / 2 + e * C / 2, (1 + e) / 2 * C); same(1 / (1 / (2 * C) + 1 / (2 * e * C)), 2 * e / (1 + e) * C)


@check('P41')
def _():
    a, b, V = sp.symbols('C1 C2 V', positive=True); v = a * V / (a + b)
    same(a * V**2 / 2 - (a + b) * v**2 / 2, a * b / (2 * (a + b)) * V**2)
    r = solve_ivp(lambda t, q: [-(q[0] / 2 - q[1] / 3) / 5, (q[0] / 2 - q[1] / 3) / 5], (0, 200), [20, 0], rtol=1e-10)
    near(r.y[0, -1] / 2, 2 * 10 / 5, 1e-6)


@check('P42')
def _():
    I = brentq(lambda I: 2 * I * I - (10 - 8 * I), 0, 10); near(I, 1); near(2 * I * I, 2)


@check('P43')
def _():
    e, n, S, k, l, V = sp.symbols('e n S k l V', positive=True); v = e * V / (k * l); I = e * n * S * v
    same(V / I, k * l / (e**2 * n * S)); same(n * S * l * k * v * v, I * V)


@check('P44')
def _():
    q, m, B, V = 2.0, 3.0, 0.5, 10.0; v = math.sqrt(2 * q * V / m)
    r = fly(lambda t, s: [s[2], s[3], q * B / m * s[3], -q * B / m * s[2]], [0, 0, v, 0], 2 * math.pi * m / (q * B), step=0.01)
    assert abs(r.y[0, -1]) < 1e-6 and abs(r.y[1, -1]) < 1e-6
    near(-r.y[1].min() / 2, math.sqrt(2 * m * V / q) / B, 1e-4); near(math.hypot(*r.y[2:, 100]), v)


@check('P45')
def _():
    I, B, e, n, h, w = sp.symbols('I B e n h w', positive=True); v = I / (e * n * h * w); same(v * B * w, I * B / (e * n * h))


@check('P46')
def _():
    E, B, m, q = 3.0, 2.0, 1.0, 1.0; T = 2 * math.pi * m / (q * B)
    r = fly(lambda t, s: [s[2], s[3], q / m * s[3] * B, q / m * (E - s[2] * B)], [0, 0, 0, 0], T, step=1e-3)
    near(r.y[0, -1] / T, E / B, 1e-5); near(np.hypot(r.y[2], r.y[3]).max(), 2 * E / B, 1e-5); assert abs(r.y[1, -1]) < 1e-6


@check('P47')
def _():
    F, R, B, l, m = 2.0, 0.5, 0.8, 0.5, 0.1
    r = fly(lambda t, s: [(F - B * l * (B * l * s[0] / R)) / m], [0], 10, step=0.01); v = r.y[0, -1]
    near(v, F * R / (B * l)**2); near(F * v, (B * l * v)**2 / R)


@check('P48')
def _():
    near(quad(lambda x: x * 3.0 * 0.4, 0, 0.7)[0], 0.5 * 0.4 * 0.7**2 * 3.0)


@check('P49')
def _():
    B, a, v, R = 0.5, 0.2, 3.0, 0.4; W = 0.5
    overlap = lambda x: max(0, min(x, W) - max(x - a, 0)) * a
    i = lambda x: -B * (overlap(x + 1e-6) - overlap(x - 1e-6)) / 2e-6 * v / R
    near(abs(i(0.1)), B * a * v / R, 1e-6); near(i(0.6), -i(0.1), 1e-6); assert abs(i(0.3)) < 1e-9
    near(abs(i(0.1))**2 * R / v, B**2 * a**2 * v / R, 1e-6)


@check('P50')
def _():
    F, m, B, l, C, a = sp.symbols('F m B l C a', positive=True)
    same(sp.solve(sp.Eq(m * a, F - B * l * (C * B * l * a)), a)[0], F / (m + B**2 * l**2 * C))


@check('P51')
def _():
    E, R, L = 6.0, 3.0, 0.5
    r = fly(lambda t, s: [(E - R * s[0]) / L], [0], 5, step=0.01); near(r.y[0, -1], E / R); assert r.y[0, 0] == 0
    stored = quad(lambda t: L * (E / L * math.exp(-R * t / L)) * E / R * (1 - math.exp(-R * t / L)), 0, 5)[0]
    near(stored, L * (E / R)**2 / 2, 1e-4)


@check('P52')
def _():
    L, C, V = 0.2, 0.05, 8.0; back = lambda t, s: s[1] if t > 0.01 else -1.0
    r = fly(lambda t, s: [s[1], -s[0] / (L * C)], [C * V, 0], 3, back); near(2 * r.t[-1], 2 * math.pi * math.sqrt(L * C))
    near(np.abs(r.y[1]).max(), V * math.sqrt(C / L), 1e-4); assert abs(r.y[0, int(np.argmax(np.abs(r.y[1])))]) < 0.01


@check('P53')
def _():
    R, L, C, w = 5.0, 0.3, 0.02, 9.0
    near(abs(R + 1j * w * L + 1 / (1j * w * C)), math.sqrt(R**2 + (w * L - 1 / (w * C))**2))
    ws = np.linspace(1, 40, 40000); near(ws[np.argmin(np.hypot(R, ws * L - 1 / (ws * C)))], 1 / math.sqrt(L * C), 1e-3)
    T = 2 * math.pi / w; assert abs(quad(lambda t: math.cos(w * t) * math.sin(w * t), 0, T)[0]) < 1e-9


H, ME, QE, CL = 6.626e-34, 9.109e-31, 1.602e-19, 2.998e8


@check('P54')
def _():
    W = 2.3 * QE; V0 = lambda nu: (H * nu - W) / QE; near((V0(9e14) - V0(7e14)) / 2e14, H / QE)


@check('P55')
def _():
    lam, th = 7.1e-11, math.radians(90)                                   # 相対論の式で厳密に解いて比べる
    p, a = H / lam, sp.Symbol('a')
    def f(l2):
        q = H / l2; pe2 = p * p + q * q - 2 * p * q * math.cos(th)
        return p * CL + ME * CL**2 - q * CL - math.sqrt(pe2 * CL**2 + ME**2 * CL**4)
    near(brentq(f, lam * 1.0001, lam * 2, xtol=1e-20) - lam, H / (ME * CL) * (1 - math.cos(th)), 1e-3); near(H / (ME * CL), 2.4e-12, 0.02)


@check('P56')
def _():
    k = 8.988e9; r = lambda n: n * n * H**2 / (4 * math.pi**2 * k * ME * QE**2); near(r(1), 5.3e-11, 0.01)
    for n in (1, 2, 3):
        v = math.sqrt(k * QE**2 / (ME * r(n))); near(2 * math.pi * r(n), n * H / (ME * v)); near((ME * v * v / 2 - k * QE**2 / r(n)) / QE, -13.6 / n**2, 2e-3)


@check('P57')
def _():
    near(H / math.sqrt(2 * ME * QE * 100), 1.2e-10, 0.03)
    d, th = 2.0, math.radians(25); u, v = np.array([math.cos(th), -math.sin(th)]), np.array([math.cos(th), math.sin(th)])
    near(abs(np.dot(np.array([0, -d]), u - v)), 2 * d * math.sin(th))


@check('P58')
def _():
    al = (238 - 206) / 4; be = 82 - (92 - 2 * al); assert (al, be) == (8, 6); near(0.5**(2), 0.25)


@check('P59')
def _():
    A, v = sp.symbols('A v', positive=True); a, b = sp.symbols('a b')
    s = [x for x in sp.solve([a + A * b - v, a**2 + A * b**2 - v**2], [a, b]) if sp.simplify(x[0] - v) != 0][0]
    same(s[0], (1 - A) / (1 + A) * v); near(0.0186 * 931.5, 17, 0.03)


if __name__ == '__main__':
    for name, fn in CHECKS.items():
        fn()
    print(f'{len(CHECKS)}題の結果を検算して、すべて一致しました')
