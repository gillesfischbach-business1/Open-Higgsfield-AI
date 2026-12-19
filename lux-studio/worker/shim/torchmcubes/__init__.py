"""Ersatz für torchmcubes (muss sonst kompiliert werden) auf Basis von PyMCubes."""
import mcubes
import numpy as np
import torch


def marching_cubes(vol: torch.Tensor, thresh: float):
    v, f = mcubes.marching_cubes(vol.detach().cpu().numpy().astype(np.float32), float(thresh))
    # torchmcubes liefert die Koordinaten in umgekehrter Achsen-Reihenfolge
    v = np.ascontiguousarray(v[:, ::-1])
    return torch.from_numpy(v.astype(np.float32)), torch.from_numpy(f.astype(np.int64))
