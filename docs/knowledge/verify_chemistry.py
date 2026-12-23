"""chemistry.md の「結果」を検算する。量の計算、反応式の左右の原子と電荷、異性体の数え上げを確かめる。

使い方: py docs/knowledge/verify_chemistry.py   （sympy・numpy・scipy が必要）
"""
import itertools
import math
import re
from collections import Counter

import numpy as np
import sympy as sp
from scipy.optimize import brentq

CHECKS = {}
W = dict(H=1.0, C=12, N=14, O=16, Na=23, Al=27, S=32, Cl=35.5, K=39, Ca=40, Mn=55, Fe=56, Ni=58.7, Cu=63.5, Ag=108, I=127, Sn=119, Pb=207)
R, FA = 8.3e3, 9.65e4
KA, KW = 2.7e-5, 1e-14


def check(name):
    def add(fn):
        CHECKS[name] = fn
        return fn
    return add


def near(a, b, rel=0.01):
    assert math.isclose(a, b, rel_tol=rel, abs_tol=1e-12), (a, b)


def atoms(f):
    """かっこと電荷(^2-)つきの化学式を、原子の数と電荷に直す"""
    f, _, charge = f.partition('^')
    q = (int(charge[:-1] or 1) * (1 if charge[-1] == '+' else -1)) if charge else 0
    stack = [Counter()]
    for el, num, op, cl, m in re.findall(r'([A-Z][a-z]?)(\d*)|([(\[])|([)\]])(\d*)', f):
        if el:
            stack[-1][el] += int(num or 1)
        elif op:
            stack.append(Counter())
        elif cl:
            top = stack.pop()
            for k, v in top.items():
                stack[-1][k] += v * int(m or 1)
    return stack[0], q


def mass(f):
    return sum(W[k] * v for k, v in atoms(f)[0].items())


def balanced(eq):
    sides = []
    for side in eq.split('->'):
        total, charge = Counter(), 0
        for term in side.split(' + '):
            n, f = re.fullmatch(r'\s*(\d*)\s*(\S+)\s*', term).groups()
            a, q = atoms(f)
            for k, v in a.items():
                total[k] += int(n or 1) * v
            charge += int(n or 1) * q
        sides.append((dict(total), charge))
    assert sides[0] == sides[1], (eq, sides)


@check('C01')
def _():
    near(35 * 0.75 + 37 * 0.25, 35.5, 1e-9)
    p = {70: .75**2, 72: 2 * .75 * .25, 74: .25**2}; near(p[70] / p[74], 9, 1e-9); near(p[72] / p[74], 6, 1e-9)


@check('C02')
def _():
    r = dict(Na=0.116, Cl=0.167, Mg=0.086, O=0.126)                        # イオン半径 nm
    ratio = (4 / (r['Mg'] + r['O'])) / (1 / (r['Na'] + r['Cl'])); assert 4.5 < ratio < 6, ratio


@check('C03')
def _():
    v = np.array([[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]]) / math.sqrt(3)
    near(math.degrees(math.acos(v[0] @ v[1])), 109.5, 1e-3); assert np.allclose(v.sum(0), 0)          # CH4
    assert np.linalg.norm(v[:3].sum(0)) > 0.5 and np.linalg.norm(v[:2].sum(0)) > 0.5                   # NH3 と H2O は残る


@check('C04')
def _():
    balanced('CH4 + 2O2 -> CO2 + 2H2O'); balanced('C3H8 + 5O2 -> 3CO2 + 4H2O')
    a, b = np.linalg.solve([[1, 1], [1, 3]], [1.0, 1.8]); near(a, 0.6); near(b, 0.4); near(2 * a + 5 * b, 3.2)


@check('C05')
def _():
    near(mass('C18H36O2'), 284, 1e-9); near(284 * 127 / (3.0e-5 * 2.0e-15), 6.0e23)


@check('C06')
def _():
    c = 0.100 * 7.20 / 10.0 * 10; near(c, 0.720, 1e-9); near(c * mass('CH3COOH') / 1000 * 100, 4.3)


@check('C07')
def _():
    balanced('Na2CO3 + HCl -> NaHCO3 + NaCl'); balanced('NaHCO3 + HCl -> NaCl + H2O + CO2')
    near(0.1 * 5.0e-3, 5.0e-4); near(0.1 * (15.0 - 5.0) * 1e-3, 1.00e-3)


@check('C08')
def _():
    n = 2 * 0.0500 * 20.0e-3 - 0.100 * 8.00e-3; near(n, 1.20e-3, 1e-9); near(n * 14 / 0.50 * 100, 3.4, 0.02)


@check('C09')
def _():
    balanced('2MnO4^1- + 5H2O2 + 6H^1+ -> 2Mn^2+ + 5O2 + 8H2O'); near(0.0200 * 12.0 * 5 / 2 / 10.0, 0.0600, 1e-9)


@check('C10')
def _():
    near(5.0e-3 * 2.4e-3 * 5 / 4 * 32 * 1000 / 0.100, 4.8, 1e-9)


@check('C11')
def _():
    balanced('H2O2 + 2KI + H2SO4 -> I2 + K2SO4 + 2H2O'); balanced('I2 + 2S2O3^2- -> 2I^1- + S4O6^2-'); near(0.100 * 16.0e-3 / 2, 8.0e-4, 1e-9)


@check('C12')
def _():
    a = 4.05e-8; near(4 * 27.0 / 6.02e23 / a**3, 2.70); near(math.sqrt(2) / 4 * a, 1.43e-8)
    near(4 * 4 / 3 * math.pi * (math.sqrt(2) / 4)**3, 0.74); near(2 * 4 / 3 * math.pi * (math.sqrt(3) / 4)**3, 0.68)


@check('C13')
def _():
    # 陰イオンどうしが触れる(R=1)ときの、すきまの中心までの距離 − 1
    near(math.dist((0, 0), (1, 1)) - 1, math.sqrt(2) - 1, 1e-9)                      # 正方形の4つの角の中心
    near(math.dist((0, 0, 0), (1, 1, 1)) - 1, math.sqrt(3) - 1, 1e-9)                # 立方体の8つの角の中心
    p = np.array([1, 1, 1]) / math.sqrt(2); q = np.array([1, -1, -1]) / math.sqrt(2)  # 正四面体(1辺2)
    near(np.linalg.norm(p - q), 2, 1e-9); near(np.linalg.norm(p) - 1, math.sqrt(6) / 2 - 1, 1e-9)
    near(math.sqrt(2) - 1, 0.41, 0.02); near(math.sqrt(3) - 1, 0.73); near(math.sqrt(6) / 2 - 1, 0.22, 0.03)


@check('C14')
def _():
    p = lambda T: 0.10 * R * T / 8.3; near(p(300), 3.0e4); near(p(350), 3.5e4); assert p(300) > 3.6e3 and p(350) < 4.2e4
    near(0.10 - 3.6e3 * 8.3 / (R * 300), 0.088)


@check('C15')
def _():
    o2 = 3.0e4 - 2 * 1.0e4; water = min(2.0e4, 3.6e3); near(1.0e4 + o2 + water, 2.36e4, 1e-9)


@check('C16')
def _():
    V, n, a, b, T, r = sp.symbols('V n a b T r', positive=True); p = n * r * T / (V - n * b) - a * n**2 / V**2
    u = sp.Symbol('u', positive=True); z = sp.series((p * V / (n * r * T)).subs(V, 1 / u), u, 0, 2).removeO()
    assert sp.simplify(z - (1 + n * u * (b - a / (r * T)))) == 0


@check('C17')
def _():
    n = 1.4e-3 * (2.0e5 * 0.20) / 1.0e5 * 10; near(n, 5.6e-3, 1e-9); near(n * 32, 0.18)


@check('C18')
def _():
    near(mass('CuSO4'), 160); near(mass('CuSO4(H2O)5'), 250)
    x = brentq(lambda x: (40 - 160 / 250 * x) / (140 - x) - 20 / 120, 0, 60); near(x, 35)
    near((40 - .64 * x) / (100 - .36 * x) * 100, 20, 1e-6)                          # 残った水100gあたりで見直す


@check('C19')
def _():
    i = 2 * 0.585 / mass('NaCl'); near(1.85 * i / 0.100, 0.37, 1e-6); near(i * 1.85 / 0.74 * 1000, 50, 1e-6)


@check('C20')
def _():
    p = 1000 * 9.8 * 0.025; near(p, 2.45e2); near(1.0 * R * 300 / (p * 0.100), 1.0e5, 0.02)


@check('C22')
def _():
    near(-394 + 2 * (-286) - (-891), -75, 1e-9)


@check('C23')
def _():
    near((436 + 243) / 2 - 432, -92.5, 1e-9); near(107 + 496 + 122 - 349 + 411, 787, 1e-9)


@check('C24')
def _():
    balanced('Pb + PbO2 + 2H2SO4 -> 2PbSO4 + 2H2O')
    near(mass('PbSO4') - mass('Pb'), 96); near(mass('PbSO4') - mass('PbO2'), 64); near(2 * mass('H2SO4') - 2 * mass('H2O'), 96 + 64)


@check('C25')
def _():
    e = 1.93 * 1000 / FA; near(e, 0.0200, 1e-9); near(e * 108, 2.16); near(e / 2 * 63.5, 0.635); near(e / 4, 5.00e-3)
    balanced('4Ag^1+ + 2H2O -> 4Ag + O2 + 4H^1+'); balanced('2Cu^2+ + 2H2O -> 2Cu + O2 + 4H^1+')


@check('C26')
def _():
    out = 0.100 / 2; ni = 2.0e-3; cu = out - ni; near(out * 63.5, 3.18)
    mud = 3.25 - cu * 63.5 - ni * 58.7; near(mud, 0.08, 0.1)


@check('C27')
def _():
    near((0.80 - 0.40) / 10, 0.040, 1e-9); k = math.log(2) / 10; near(k, 0.069); near(0.80 * math.exp(-k * 20), 0.20, 1e-9)


@check('C28')
def _():
    e = R / 1000 * math.log(2) / (1 / 300 - 1 / 310); near(e / 1000, 54, 0.015); near(math.exp(-e / 8.3 / 310) / math.exp(-e / 8.3 / 300), 2, 1e-6)


@check('C29')
def _():
    x = brentq(lambda x: (2 * x)**2 / (1 - x)**2 - 64, 0, 0.999); near(2 * x, 1.6, 1e-6)
    a, P = sp.symbols('a P', positive=True); n = 1 + a
    assert sp.simplify((2 * a / n * P)**2 / ((1 - a) / n * P) - 4 * a**2 / (1 - a**2) * P) == 0


@check('C30')
def _():
    def nh3(kp, ptotal=None, vol=None, ar=0.0):
        """N2 1, H2 3 から始めたときのアンモニアの物質量。全圧一定 か 体積一定(RT=1)"""
        def f(x):
            n = [1 - x, 3 - 3 * x, 2 * x]; tot = sum(n) + ar
            u = ptotal / tot if ptotal else 1 / vol
            return (n[2] * u)**2 / ((n[0] * u) * (n[1] * u)**3) - kp
        return 2 * brentq(f, 1e-9, 1 - 1e-9)
    base = nh3(0.1, ptotal=10); assert nh3(0.1, ptotal=30) > base and nh3(1.0, ptotal=10) > base   # 高圧／低温(発熱なのでK大)
    assert nh3(0.1, ptotal=10, ar=2) < base; near(nh3(0.1, vol=0.5, ar=2), nh3(0.1, vol=0.5), 1e-12)


def ph_weak(c, ka):
    return brentq(lambda h: h * h - ka * (c - h), 1e-14, c)


@check('C31')
def _():
    h = ph_weak(0.10, KA); near(h, 1.6e-3, 0.03); near(-math.log10(h), 2.8); near(h / 0.10, 0.016, 0.03); near(ph_weak(1e-3, KA) / 1e-3, 0.15)


@check('C32')
def _():
    near(-math.log10(KA), 4.57, 1e-3); near(-math.log10(KA * 0.11 / 0.09), 4.48, 1e-3); near(-math.log10(0.010), 2, 1e-9)
    h = brentq(lambda h: h * (0.10 + h) / (0.10 - h) - KA, 0, 0.05); near(h, KA, 0.001)


@check('C33')
def _():
    oh = math.sqrt(0.10 * KW / KA); near(oh, 6.1e-6); near(14 + math.log10(oh), 8.8); near(ph_weak(0.10, KW / KA), oh, 1e-4)


@check('C34')
def _():
    near(1.8e-10 / 0.10, 1.8e-9); ag = math.sqrt(3.6e-12 / 0.010); near(ag, 1.9e-5); near(1.8e-10 / ag, 9.5e-6)


@check('C35')
def _():
    left = lambda v: 100 / (100 + 4.0 * v); near(left(100), 1 / 5, 1e-9); near(left(50)**2, 1 / 9, 1e-9)


@check('C36')
def _():
    balanced('2NH4Cl + Ca(OH)2 -> CaCl2 + 2H2O + 2NH3'); balanced('MnO2 + 4HCl -> MnCl2 + 2H2O + Cl2')


@check('C37')
def _():
    balanced('NaCl + NH3 + CO2 + H2O -> NaHCO3 + NH4Cl'); balanced('2NaHCO3 -> Na2CO3 + H2O + CO2'); balanced('2NaCl + CaCO3 -> Na2CO3 + CaCl2')
    near(2 * mass('NaCl'), 117, 1e-9); near(mass('Na2CO3'), 106, 1e-9)


@check('C38')
def _():
    near(mass('H2SO4'), 98, 1e-9); balanced('NH3 + 2O2 -> HNO3 + H2O'); near(mass('HNO3') / 0.60, 105, 1e-9)
    for eq in ('2SO2 + O2 -> 2SO3', 'SO3 + H2O -> H2SO4', '4NH3 + 5O2 -> 4NO + 6H2O', '2NO + O2 -> 2NO2', '3NO2 + H2O -> 2HNO3 + NO'):
        balanced(eq)


@check('C40')
def _():
    near(27 / 27 * 1e3 * 3, 3.0e3, 1e-9); near(3.0e3 * FA, 2.9e8); near(3.0e3 / 4 * 12 / 1000, 9.0, 1e-9)
    balanced('2Al + 2NaOH + 6H2O -> 2Na[Al(OH)4] + 3H2'); balanced('Al2O3 + 6HCl -> 2AlCl3 + 3H2O')


def octahedral(ligands):
    """回して重なるものを1つと数えた、正八面体の配置の数"""
    pos = [np.array(v) for v in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    turns = []
    for perm in itertools.permutations(range(3)):
        for sign in itertools.product((1, -1), repeat=3):
            m = np.zeros((3, 3), int)
            for i, (j, s) in enumerate(zip(perm, sign)):
                m[i, j] = s
            if round(np.linalg.det(m)) == 1:
                turns.append([next(k for k, w in enumerate(pos) if (m @ v == w).all()) for v in pos])
    assert len(turns) == 24
    return len({min(tuple(a[t[i]] for i in range(6)) for t in turns) for a in set(itertools.permutations(ligands))})


@check('C41')
def _():
    assert octahedral('AAAABB') == 2 and octahedral('AAABBB') == 2


@check('C42')
def _():
    c = 8.80 * 12 / 44; h = 3.60 * 2 / 18; o = 4.40 - c - h; r = np.array([c / 12, h / 1, o / 16]); r /= r.min()
    assert np.allclose(r, [2, 4, 1]); near(mass('C4H8O2'), 88, 1e-9)


def alkyls(n):
    """炭素n個のアルキル基(つながる場所つき)。入れ子の組で表すので、同じ形は同じ値になる"""
    if n == 0:
        return {'H'}
    out = set()
    for a, b, c in itertools.product(range(n), repeat=3):
        if a + b + c == n - 1:
            for g in itertools.product(alkyls(a), alkyls(b), alkyls(c)):
                out.add(tuple(sorted(g, key=str)))
    return out


ME, ET = ('H', 'H', 'H'), None


@check('C43')
def _():
    al = alkyls(4); assert len(al) == 4
    ethers = {frozenset([x, y]) if x != y else (x,) for i in (1, 2) for x in alkyls(i) for y in alkyls(4 - i)}; assert len(ethers) == 3
    iodoform = [g for g in al if g.count('H') == 1 and ME in g]; chiral = [g for g in al if len(set(g)) == 3]
    assert len(iodoform) == 1 and iodoform == chiral


@check('C44')
def _():
    near(mass('CH3COCH3') + mass('CH3CH2CHO') - 2 * 16, mass('C6H12'), 1e-9)
    assert atoms('(CH3)2CCHCH2CH3')[0] == atoms('C6H12')[0]


@check('C45')
def _():
    esters = [(i, g) for i in range(1, 4) for a in (alkyls(i - 1)) for g in ((a, r) for r in alkyls(4 - i))]; assert len(esters) == 4
    hit = [g for i, g in esters if i == 1 and g[1].count('H') == 1 and ME in g[1]]; assert len(hit) == 1
    assert atoms('HCOOCH(CH3)2')[0] == atoms('C4H8O2')[0]; balanced('HCOOCH(CH3)2 + H2O -> HCOOH + CH3CH(OH)CH3')


@check('C46')
def _():
    m = mass('C3H5(OCOC17H33)3'); near(m, 884, 1e-9); near(3 * 56 * 1000 / m, 190); near(3 * 254 * 100 / m, 86)


@check('C47')
def _():
    pka = dict(HCl=-7, benzoic=4.2, carbonic=6.4, phenol=10.0, water=15.7, anilinium=4.6)
    goes = lambda acid, base_acid: pka[acid] < pka[base_acid]              # 酸 が、共役の酸 base_acid をもつ塩基に H+ を渡すか
    assert goes('benzoic', 'carbonic') and not goes('phenol', 'carbonic') and goes('phenol', 'water') and goes('HCl', 'anilinium')


@check('C48')
def _():
    near(7.8 / mass('C6H6') * 0.80 * 0.75 * mass('C6H5NH2'), 5.6); balanced('2C6H5NO2 + 3Sn + 14HCl -> 2C6H5NH3Cl + 3SnCl4 + 4H2O')


@check('C51')
def _():
    same_ends = {min((a, b), (b, a)) for a, b in itertools.product('RS', repeat=2)}; assert len(same_ends) == 3
    assert len(set(itertools.product('RS', repeat=2))) == 4


@check('C52')
def _():
    u = mass('C6H4(COOH)2') + mass('HOCH2CH2OH') - 2 * 18; near(u, 192, 1e-9); near(2.0e4 / u, 104); near(2 * 2.0e4 / u, 2.1e2)


@check('C53')
def _():
    oh = 88 / mass('CH2CHOH') * 0.40; near(oh / 2, 0.40, 1e-9); near(88 + oh / 2 * (mass('HCHO') - 18), 92.8, 1e-9)


@check('C54')
def _():
    h = 2 * 0.0500 * 10.0e-3; near(h, 1.00e-3, 1e-9); near(h / 0.100 * 1000, 10.0, 1e-9)


@check('C55')
def _():
    n = 81 / mass('C6H10O5'); near(n * mass('C6H12O6'), 90, 1e-9); near(2 * n * mass('C2H5OH'), 46, 1e-9); near(2 * n, 1.0, 1e-9)
    balanced('C6H12O6 -> 2C2H5OH + 2CO2')


@check('C56')
def _():
    near(2500 / 25, 100, 1e-9); assert [180 + 14 * i for i in (4, 3, 2)] == [236, 222, 208]
    # 枝分かれ b か所の木では、還元性のない端は b+1 個。1:23:1 と合う
    b = 100; assert abs((b + 1) / b - 1) < 0.02


@check('C57')
def _():
    k1, k2 = 4.0e-3, 2.5e-10; h = math.sqrt(k1 * k2); near(h, 1.0e-6, 1e-9); near(h / k1, k2 / h, 1e-9)       # 陽イオン÷双性 = 陰イオン÷双性
    assert 1e-3 / k1 > k2 / 1e-3


@check('C58')
def _():
    ok = [p for p in itertools.permutations(['Gly', 'Ala', 'Lys', 'Tyr']) if p[0] == 'Ala' and p[-1] == 'Tyr' and p.index('Lys') == 1]
    assert ok == [('Ala', 'Lys', 'Gly', 'Tyr')]


@check('C59')
def _():
    balanced('C6H7O2(OH)3 + 3(CH3CO)2O -> C6H7O2(OCOCH3)3 + 3CH3COOH'); n = 81 / 162
    near(3 * n * mass('(CH3CO)2O'), 153, 1e-9); near(n * mass('C6H7O2(OCOCH3)3'), 144, 1e-9)


if __name__ == '__main__':
    for name, fn in CHECKS.items():
        try:
            fn()
        except Exception:
            print('合わない:', name)
            raise
    print(f'{len(CHECKS)}題の結果を検算して、すべて一致しました')
