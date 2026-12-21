"""scipy.constants のうち IOData が使う値だけ（CODATA 2022。scipy 1.15 以降、ローカル版で入るものと同じ値）"""
angstrom = 1e-10
calorie = 4.184

_VALUES = {
    "atomic unit of length": 5.29177210544e-11,
    "Bohr radius": 5.29177210544e-11,
    "hartree-electron volt relationship": 27.211386245981,
    "atomic unit of time": 2.4188843265864e-17,
    "electron mass": 9.1093837139e-31,
    "Avogadro constant": 6.02214076e23,
    "Hartree energy": 4.359744722206e-18,
}


def value(key):
    return _VALUES[key]
