"""scipy.special のうち IOData が使う factorial2・binom だけ"""
from math import comb, prod

import numpy as np


def _f2(n: int) -> int:
    return prod(range(n, 0, -2)) if n > 0 else (1 if n == 0 else 0)


def factorial2(n, exact=True):
    """n!!（n < 0 は 0、scipy と同じ）。整数でも整数の配列でもよい"""
    if isinstance(n, np.ndarray):
        return np.array([_f2(int(x)) for x in n.ravel()], dtype=np.int64).reshape(n.shape)
    return _f2(int(n))


def binom(n, k):
    n, k = int(n), int(k)
    if k < 0 or k > n:
        return 0.0
    return float(comb(n, k))
