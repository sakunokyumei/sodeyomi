import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import torch
from sodeyomi import forecast
from sodeyomi._forecast import WEIGHTS
from training.forecast import Forecast, samples

torch.set_num_threads(3)
_, val, test = samples(Path(sys.argv[1]))
model = Forecast()
model.load_state_dict({k: torch.tensor(v) for k, v in WEIGHTS.items()})


def ewma(d, a):
    x = d[:, 0]
    for i in range(1, 60):
        x = x * (1 - a) + a * d[:, i]
    return (x - d[:, -1]).abs().mean().item()


a = min(
    [0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.7, 0.9],
    key=lambda a: ewma(val, a),
)
print("EWMA", a, ewma(test, a))
with torch.no_grad():
    x = test[:, :-1]
    y = test[:, -1]
    pred = torch.cat([model(b) for b in x.split(512)])
    p = np.array(
        [forecast(x[i].expm1().round().int().tolist()) for i in range(0, len(x), 37)]
    )
    print(
        "sample size",
        len(p),
        "max log deviation",
        abs(np.log1p(p) - pred[::37].numpy()).max(),
    )
    for m in [
        x[:, -5:].mean(1) < 1,
        (x[:, -5:].mean(1) >= 1) & (x[:, -5:].mean(1) < 3),
        x[:, -5:].mean(1) >= 3,
    ]:
        print(
            int(m.sum()),
            "last 5",
            (x[m, -5:].mean(1) - y[m]).abs().mean().item(),
            "model",
            (pred[m] - y[m]).abs().mean().item(),
        )
