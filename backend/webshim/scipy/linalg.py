"""scipy.linalg のうち IOData が使う eigh（一般化固有値問題 A v = λ B v を含む）だけ"""
import numpy as np


def eigh(a, b=None):
    if b is None:
        return np.linalg.eigh(a)
    L = np.linalg.cholesky(b)
    Li = np.linalg.inv(L)
    w, v = np.linalg.eigh(Li @ a @ Li.T)
    return w, Li.T @ v
