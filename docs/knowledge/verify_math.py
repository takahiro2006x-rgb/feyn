"""math.md の「結果」を検算する。数え上げ・数値計算・数式処理で、書いた答えと別の道から比べる。

使い方: py docs/knowledge/verify_math.py   （sympy・numpy・scipy が必要）
"""
import cmath
import math
from fractions import Fraction as F
from itertools import combinations, permutations, product

import numpy as np
import sympy as sp
from scipy.integrate import quad

CHECKS = {}
x, t, k, n = sp.symbols('x t k n')


def check(name):
    def add(fn):
        CHECKS[name] = fn
        return fn
    return add


def near(a, b, rel=1e-6):
    assert math.isclose(a, b, rel_tol=rel, abs_tol=1e-9), (a, b)


@check('M01')
def _():
    a, b = np.roots([1, -3, 1]); near(a**2 + b**2, 7); near(a**3 + b**3, 18); near(a**4 + b**4, 47)


@check('M02')
def _():
    xs = np.linspace(0, 2, 20001)
    for a in np.linspace(-2, 4, 25):
        y = xs**2 - 2 * a * xs + 3
        near(y.min(), 3 if a < 0 else 3 - a * a if a <= 2 else 7 - 4 * a, 1e-6); near(y.max(), 7 - 4 * a if a < 1 else 3)


@check('M03')
def _():
    for a in np.linspace(-9.95, 9.95, 200):
        r = np.roots([1, -2 * a, a + 6]); ok = abs(r[0].imag) < 1e-12 and abs(r[0] - r[1]) > 1e-9 and min(r.real) > 1
        assert ok == (3 < a < 7), a


@check('M04')
def _():
    xs = np.linspace(-5, 5, 2001); assert all(v < 2 for v in xs if v * v < 4 - 1e-12); assert -3 < 2 and not (-3)**2 < 4


@check('M05')
def _():
    a, b, c = 3, 5, 7; ang = math.acos((a * a + b * b - c * c) / (2 * a * b)); near(math.degrees(ang), 120)
    s = 7.5; A = math.sqrt(s * (s - a) * (s - b) * (s - c)); near(A, 15 * math.sqrt(3) / 4)
    near(a * b * c / (4 * A), 7 / math.sqrt(3)); near(A / s, math.sqrt(3) / 2)


@check('M06')
def _():
    p = np.array([[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]]) / math.sqrt(8)      # 1辺1、中心は原点
    near(np.linalg.norm(p[0] - p[1]), 1); near(abs(np.linalg.det(p[1:] - p[0])) / 6, math.sqrt(2) / 12)
    near(np.linalg.norm(p[0]), math.sqrt(6) / 4); face = p[1:].mean(0); near(np.linalg.norm(face), math.sqrt(6) / 12)
    near(np.linalg.norm(p[0] - face), math.sqrt(6) / 3)


@check('M07')
def _():
    a, b = np.array([1, 2, 3, 4, 5.]), np.array([2, 4, 5, 4, 5.]); r = np.corrcoef(a, b)[0, 1]; near(r, 0.77, 0.01)
    c = 3 * a + 5; near(c.mean(), 3 * a.mean() + 5); near(c.var(), 9 * a.var()); near(np.corrcoef(c, b)[0, 1], r)


def cross(p, q, r, s):
    """直線pqと直線rsの交点"""
    m = np.array([q - p, r - s]).T; return p + (q - p) * np.linalg.solve(m, r - p)[0]


@check('M08')
def _():
    A, B, C = np.array([0.3, 4.]), np.array([-1., 0.]), np.array([5., 0.5]); D, E = B + (C - B) * 2 / 3, (C + A) / 2
    P = cross(A, D, B, E); Q = cross(C, P, A, B); d = np.linalg.norm
    near(d(Q - A) / d(B - Q), 1 / 2); near(d(P - A) / d(D - P), 3 / 2)


@check('M09')
def _():
    ways = set(combinations(range(9), 4)); assert len(ways) == 126
    assert sum(1 for w in ways if sum(i < 4 for i in w) == 2) == 60


@check('M10')
def _():
    room = [r for r in product(range(3), repeat=6)]
    even = [r for r in room if all(r.count(i) == 2 for i in range(3))]; assert len(even) == 90
    assert len({frozenset(frozenset(j for j in range(6) if r[j] == i) for i in range(3)) for r in even}) == 15
    assert sum(1 for r in room if len(set(r)) == 3) == 540


@check('M11')
def _():
    assert F(1, 100) * F(9, 10) / (F(1, 100) * F(9, 10) + F(99, 100) * F(5, 100)) == F(2, 13)


@check('M12')
def _():
    win = games = F(0)
    def go(a, b, p):
        nonlocal win, games
        if 3 in (a, b):
            win += p * (a == 3); games += p * (a + b); return
        go(a + 1, b, p * F(2, 3)); go(a, b + 1, p * F(1, 3))
    go(0, 0, F(1)); assert win == F(64, 81) and games == F(107, 27)


@check('M13')
def _():
    assert {i * i % 3 for i in range(300)} == {0, 1}; sq = {i * i: i for i in range(1, 201)}
    assert all(a % 3 == 0 or b % 3 == 0 for a in range(1, 200) for b in range(a, 200) if a * a + b * b in sq)


@check('M14')
def _():
    got = {(a, b) for a in range(-200, 200) for b in range(-300, 300) if 17 * a + 12 * b == 1}
    assert got == {p for p in ((12 * j + 5, -17 * j - 7) for j in range(-40, 40)) if -200 <= p[0] < 200 and -300 <= p[1] < 300}


@check('M15')
def _():
    assert {(a, b) for a in range(1, 100) for b in range(1, 100) if a * b - 3 * a - 2 * b == 0} == {(3, 9), (4, 6), (5, 5), (8, 4)}


@check('M16')
def _():
    r = sorted(np.roots([1, -4, 9, -10]), key=lambda z: z.imag); assert np.allclose(r, [1 - 2j, 2, 1 + 2j])


@check('M17')
def _():
    v = np.linspace(0.2, 6, 580001); a = v + 4 / v; near(a.min(), 4); near(v[a.argmin()], 2, 1e-4)
    b = (v + 1 / v) * (v + 4 / v); near(b.min(), 9); near(v[b.argmin()], math.sqrt(2), 1e-4)


@check('M18')
def _():
    assert set(sp.solve(sp.discriminant(sp.expand(x**2 + (2 * x + k)**2 - 5), x), k)) == {5, -5}
    r = np.roots([5, 4 * 3, 9 - 5]); near(abs(r[0] - r[1]) * math.sqrt(5), 2 * math.sqrt(5 - 9 / 5))


@check('M19')
def _():
    for a in np.linspace(0, 6.2, 40):
        near(math.hypot((4 + 2 * math.cos(a)) / 2 - 2, math.sin(a)), 1)


@check('M20')
def _():
    g = np.linspace(0, 9, 901); X, Y = np.meshgrid(g, g); ok = (2 * X + Y <= 8 + 1e-9) & (X + 3 * Y <= 9 + 1e-9)
    s = np.where(ok, X + Y, -1); i = np.unravel_index(s.argmax(), s.shape); near(s.max(), 5); near(X[i], 3); near(Y[i], 2)


@check('M21')
def _():
    ts = np.linspace(-20, 20, 400001)
    for X, Y in ((1, 0.9), (1, 1.1), (-2, 3.9), (-2, 4.1), (0, -1), (0, 0.1)):
        assert (abs(2 * ts * X - ts**2 - Y).min() < 1e-3) == (Y <= X * X)


@check('M22')
def _():
    v = np.linspace(0, 2 * math.pi, 1000001); y = np.sin(v) + np.cos(v) + np.sin(2 * v); near(y.max(), 1 + math.sqrt(2)); near(y.min(), -1.25)


@check('M23')
def _():
    s = str(3**50); assert len(s) == 24 and s[0] == '7'; near(50 * 0.4771, 23.855)


@check('M24')
def _():
    for K in (-3.1, -2.9, -2.5, -2.1, -1.9):
        r = np.roots([-2, 3, 0, -3 - K]); assert (sum(abs(r.imag) < 1e-9) == 3) == (-3 < K < -2)
    f = x**3 - 3 * x; assert sp.expand((f.diff(x).subs(x, t) * (1 - t) + f.subs(x, t)) - (-2 * t**3 + 3 * t**2 - 3)) == 0


@check('M25')
def _():
    assert sp.integrate(x + 2 - x**2, (x, -1, 2)) == sp.Rational(9, 2)


@check('M26')
def _():
    f = 2 * x - 4; assert sp.expand(2 * x + sp.integrate(f, (x, 0, 2)) - f) == 0


@check('M27')
def _():
    a = b = 1
    for i in range(1, 15):
        assert a == 2 * 3**(i - 1) - 1 and b == 3 * 2**(i - 1) - i - 1; a, b = 3 * a + 2, 2 * b + i


@check('M28')
def _():
    assert all(sum(j * 2**(j - 1) for j in range(1, N + 1)) == (N - 1) * 2**N + 1 for N in range(1, 20))


@check('M29')
def _():
    start = 1
    for N in range(1, 30):
        g = list(range(start, start + N)); assert g[0] == N * (N - 1) // 2 + 1 and sum(g) == N * (N * N + 1) // 2
        if 100 in g: assert N == 14 and g.index(100) == 8
        start += N


@check('M30')
def _():
    p = [F(1), F(0), F(0)]
    for i in range(12):
        assert p[0] == F(1, 3) + F(2, 3) * F(-1, 2)**i; p = [(sum(p) - q) / 2 for q in p]


@check('M31')
def _():
    assert 2**5 > 25 and all(2**i > i * i for i in range(5, 200)); K = sp.Symbol('K'); assert sp.expand(2 * K**2 - (K + 1)**2 - ((K - 1)**2 - 2)) == 0


@check('M32')
def _():
    w = 1.96 * math.sqrt(0.6 * 0.4 / 400); near(0.6 - w, 0.552, 1e-3); near(0.6 + w, 0.648, 1e-3); near((0.6 - 0.5) / math.sqrt(0.25 / 400), 4)


@check('M33')
def _():
    assert sp.limit((1 - sp.cos(x)) / x**2, x, 0) == sp.Rational(1, 2); assert sum(F(1, i * (i + 1)) for i in range(1, 1000)) == 1 - F(1, 1000)


@check('M34')
def _():
    a = 1.0
    for _ in range(40):
        b = math.sqrt(a + 2); assert abs(b - 2) <= abs(a - 2) / 2 + 1e-15; a = b
    near(a, 2)


@check('M35')
def _():
    f = x * sp.exp(-x); assert sp.solve(f.diff(x), x) == [1] and sp.solve(f.diff(x, 2), x) == [2]
    v = np.linspace(-3, 40, 2000001); y = v * np.exp(-v)
    for K, c in ((-1, 1), (0.0000001, 2), (0.2, 2), (0.36, 2), (0.37, 0)):
        assert np.count_nonzero(np.diff(np.sign(y - K))) == c, K


@check('M36')
def _():
    X = sp.Symbol('X', positive=True)
    assert sp.simplify((sp.log(1 + X) - X + X**2 / 2).diff(X) - X**2 / (1 + X)) == 0; assert sp.simplify((X - sp.log(1 + X)).diff(X) - X / (1 + X)) == 0


@check('M37')
def _():
    near(quad(lambda v: 1 / (1 + v * v), 0, 1)[0], math.pi / 4); near(quad(math.log, 1, math.e)[0], 1); near(quad(lambda v: v * math.sin(v), 0, math.pi)[0], math.pi)


@check('M38')
def _():
    near(quad(lambda v: (1 - math.cos(v))**2, 0, 2 * math.pi)[0], 3 * math.pi)


@check('M39')
def _():
    near(quad(lambda v: math.pi * math.sin(v)**2, 0, math.pi)[0], math.pi**2 / 2)
    near(quad(lambda y: math.pi * ((math.pi - math.asin(y))**2 - math.asin(y)**2), 0, 1)[0], 2 * math.pi**2)   # y軸まわりを輪切りで
    near(quad(lambda z: (2 * math.sqrt(1 - z * z))**2, -1, 1)[0], 16 / 3)


@check('M40')
def _():
    near(quad(lambda v: math.hypot(1 - math.cos(v), math.sin(v)), 0, 2 * math.pi)[0], 8); near(quad(lambda v: math.sqrt(1 + math.sinh(v)**2), 0, 1)[0], (math.e - 1 / math.e) / 2)


@check('M41')
def _():
    N = 10**6; near((1 / np.arange(N + 1, 2 * N + 1)).sum(), math.log(2), 1e-5)


@check('M42')
def _():
    first = quad(lambda v: math.exp(-v) * math.sin(v), 0, math.pi)[0]; q = math.exp(-math.pi); near(first, (1 + q) / 2)
    near(sum(quad(lambda v: abs(math.exp(-v) * math.sin(v)), j * math.pi, (j + 1) * math.pi)[0] for j in range(12)), (1 + q) / (2 * (1 - q)))


@check('M43')
def _():
    A, B = np.array([3., 1.]), np.array([1., 4.]); O = np.zeros(2); assert np.allclose(cross(A, B * 2 / 3, B, A / 2), A / 4 + B / 2)


@check('M44')
def _():
    A = np.array([3., 0.]); B = np.array([1., math.sqrt(3)]); near(A @ B, 3); near(np.linalg.norm(B), 2)
    near(abs(A[0] * B[1] - A[1] * B[0]) / 2, 3 * math.sqrt(3) / 2); H = A / 9 + B * 2 / 3
    assert abs(H @ (B - A)) < 1e-12 and abs((H - A) @ B) < 1e-12 and abs((H - B) @ A) < 1e-12


@check('M45')
def _():
    rng = np.random.default_rng(0); s = rng.random((400000, 2)) * 2; m = s.sum(1); inside = ((m >= 1) & (m <= 2)).mean() * 4
    near(inside / (((m <= 1).mean()) * 4), 3, 0.02)                     # 係数の平面での面積の比は、図形の面積の比と同じ


@check('M46')
def _():
    A, B, C = np.eye(3) * [1, 2, 3]; h = np.array([36, 18, 12]) / 49; assert abs(h @ (B - A)) < 1e-12 and abs(h @ (C - A)) < 1e-12
    near(h[0] / 1 + h[1] / 2 + h[2] / 3, 1); near(np.linalg.norm(h), 6 / 7); near(abs(np.linalg.det([A, B, C])) / 6, 1)
    near(np.linalg.norm(np.cross(B - A, C - A)) / 2, 7 / 2)


@check('M47')
def _():
    assert abs((1 + 1j)**10 - 32j) < 1e-9; assert all(abs(z**3 - 8j) < 1e-9 for z in (math.sqrt(3) + 1j, -math.sqrt(3) + 1j, -2j))


@check('M48')
def _():
    a, b = 1 + 2j, 4 - 1j; c = a + (b - a) * cmath.exp(1j * math.pi / 3); near(abs(c - a), abs(b - a)); near(abs(c - b), abs(b - a))
    for v in np.linspace(0.1, 6.2, 30):
        z = -1 + 2 * cmath.exp(1j * v); near(abs(z - 3), 2 * abs(z)); near((1 / (1 + cmath.exp(1j * v / 2))).real, 0.5)


@check('M49')
def _():
    m, c = sp.symbols('m c'); d = sp.discriminant(sp.expand(4 * x**2 + 9 * (m * x + c)**2 - 36), x); assert sp.simplify(d.subs(c, sp.sqrt(9 * m**2 + 4))) == 0
    for v in np.linspace(0.05, 1.5, 9):                                  # 円周上の点から引いた2本の接線の傾きの積
        X, Y = math.sqrt(13) * math.cos(v), math.sqrt(13) * math.sin(v)
        if abs(X * X - 9) > 1e-6:
            r = np.roots([X * X - 9, -2 * X * Y, Y * Y - 4]); near(r[0] * r[1], -1, 1e-6)
    p = (3 * math.cos(1), 2 * math.sin(1)); s = math.sqrt(5); near(math.dist(p, (s, 0)) + math.dist(p, (-s, 0)), 6)


@check('M50')
def _():
    for v in np.linspace(0, 6.2, 40):
        r = 2 * math.cos(v); near((r * math.cos(v) - 1)**2 + (r * math.sin(v))**2, 1)
        r = 3 / (2 + math.cos(v)); near((r * math.cos(v) + 1)**2 / 4 + (r * math.sin(v))**2 / 3, 1)


if __name__ == '__main__':
    for name, fn in CHECKS.items():
        try:
            fn()
        except Exception:
            print('合わない:', name); raise
    print(f'{len(CHECKS)}題の結果を検算して、すべて一致しました')
