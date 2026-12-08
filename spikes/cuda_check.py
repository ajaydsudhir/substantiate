"""Check that PyTorch can use the GPU and report the CUDA build it was made with."""

import torch


def main() -> None:
    print(f"torch version: {torch.__version__}")
    print(f"built with CUDA: {torch.version.cuda}")
    available = torch.cuda.is_available()
    print(f"cuda available: {available}")
    if available:
        print(f"device 0: {torch.cuda.get_device_name(0)}")
        total_bytes = torch.cuda.get_device_properties(0).total_memory
        print(f"device 0 memory: {total_bytes / 2**30:.1f} GiB")


if __name__ == "__main__":
    main()
