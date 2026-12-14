import torch


def get_device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def hardware_label() -> str:
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        mem = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 3))
        return f"{name} ({mem}GB) · PyTorch {torch.__version__} · CUDA {torch.version.cuda}"
    return f"CPU · PyTorch {torch.__version__}"


def device_label() -> str:
    if torch.cuda.is_available():
        return f"cuda:0 ({torch.cuda.get_device_name(0)})"
    return "CPU"
