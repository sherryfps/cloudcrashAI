"""Predictors that copy one feature column. Used when a baseline wins validation."""

from __future__ import annotations

import numpy as np


class ColumnBaseline:
    def __init__(self, index: int, name: str):
        self.index = int(index)
        self.name = name

    def predict(self, values):
        matrix = np.asarray(values)
        return matrix[:, self.index]
