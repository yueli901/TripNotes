"""Fetch just the optional CPU punctuation model. Camera roll never enters this process."""
import argparse
import hashlib
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

NAME = "sherpa-onnx-punct-ct-transformer-zh-en-vocab272727-2024-04-12"
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/punctuation-models/" + NAME + ".tar.bz2"
SHA256 = "e93593a6dbd69a07f8734ef269dbe861a379755f8d1c8354719432116f2c44bd"


def verified(path):
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256


def fetch(dest):
    if verified(dest/"punct.onnx"):
        return
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        archive = Path(tmp) / "model.tar.bz2"
        subprocess.run(["curl", "-fsSL", "--speed-limit", "1024", "--speed-time", "60", "--retry", "2", "-o", str(archive), URL], check=True)
        with tarfile.open(archive, "r|bz2") as pack:
            for member in pack:
                if member.isfile() and member.name == NAME + "/model.onnx":
                    with (Path(tmp)/"model.onnx").open("wb") as target:
                        shutil.copyfileobj(pack.extractfile(member), target)
                    break
        model = Path(tmp)/"model.onnx"
        if not verified(model):
            raise ValueError("unexpected model checksum")
        model.replace(dest/"punct.onnx")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    fetch(parser.parse_args(argv).destination)


if __name__ == "__main__":
    main()
