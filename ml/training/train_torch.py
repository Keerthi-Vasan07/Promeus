"""PyTorch training of the same 12-16-8-2 MLP (optional path; requires `pip install torch`).

STATUS: provided for the TensorFlow Lite Micro deployment path; NOT executed in the repository's test run
(the shipped artifact is produced by ml/training/train_numpy.py, which has no heavy dependencies).
    python -m ml.training.train_torch --out ml/exported_models/edge_model_torch.pt
"""
import argparse

from ml.training.train_numpy import make_dataset


def main() -> None:
    import torch
    from torch import nn
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="ml/exported_models/edge_model_torch.pt"); ap.add_argument("--epochs", type=int, default=200)
    a = ap.parse_args()
    X, y = make_dataset(1500, 11)
    mean, std = X.mean(0), X.std(0) + 1e-6
    Xt, yt = torch.tensor((X - mean) / std, dtype=torch.float32), torch.tensor(y)
    net = nn.Sequential(nn.Linear(12, 16), nn.ReLU(), nn.Linear(16, 8), nn.ReLU(), nn.Linear(8, 2))
    opt = torch.optim.Adam(net.parameters(), 1e-2)
    for _ in range(a.epochs):
        for idx in torch.randperm(len(yt)).split(128):
            opt.zero_grad(); loss = nn.functional.cross_entropy(net(Xt[idx]), yt[idx]); loss.backward(); opt.step()
    acc = (net(Xt).argmax(1) == yt).float().mean().item()
    torch.save({"state": net.state_dict(), "mean": mean, "std": std}, a.out)
    print(f"saved {a.out}; train accuracy {acc:.4f}")


if __name__ == "__main__":
    main()
