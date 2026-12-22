"""Vendor the Uniswap V2 contracts used by the v0.8 real-DEX world (build/univ2_artifacts.json).

The artifacts come unchanged from Uniswap's own npm packages: @uniswap/v2-core 1.0.1 (Factory, Pair)
and @uniswap/v2-periphery 1.1.0-beta.0 (Router02). These are the builds deployed on Ethereum mainnet: the
Pair's init code hash is 0x96e8ac42...845f, the value Router02 hard-codes. The tarballs' sha256 are pinned.

  python scripts/fetch_univ2.py                 # download from registry.npmjs.org
  python scripts/fetch_univ2.py --from-dir DIR  # use tarballs already in DIR
"""
import argparse
import hashlib
import io
import json
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "univ2_artifacts.json"
PKGS = {
    "v2-core-1.0.1.tgz": ("https://registry.npmjs.org/@uniswap/v2-core/-/v2-core-1.0.1.tgz",
                          "f01288aaf73a89d2ff541b7276cec215ce2c480cafbed33b0da9c89853f976a2", ["UniswapV2Factory", "UniswapV2Pair"]),
    "v2-periphery-1.1.0-beta.0.tgz": ("https://registry.npmjs.org/@uniswap/v2-periphery/-/v2-periphery-1.1.0-beta.0.tgz",
                                      "c3f1cda4ee1e00e877eb15ab508e574dfd6ae5e742be97fef41105d84a198784", ["UniswapV2Router02"]),
}
PAIR_INIT_HASH = "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-dir", default=None)
    a = ap.parse_args()
    out = {"_source": {}}
    for fname, (url, sha, names) in PKGS.items():
        blob = (Path(a.from_dir) / fname).read_bytes() if a.from_dir else urllib.request.urlopen(url, timeout=60).read()
        got = hashlib.sha256(blob).hexdigest()
        if got != sha:
            raise SystemExit(f"{fname}: sha256 {got} does not match the pinned {sha}")
        out["_source"][fname] = {"url": url, "sha256": sha}
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
            for n in names:
                j = json.load(tf.extractfile(f"package/build/{n}.json"))
                bc = j["evm"]["bytecode"]["object"] if isinstance(j.get("evm"), dict) else j["bytecode"]
                out[n] = {"abi": j["abi"], "bytecode": bc if bc.startswith("0x") else "0x" + bc}
    from web3 import Web3
    h = Web3.keccak(hexstr=out["UniswapV2Pair"]["bytecode"]).hex().removeprefix("0x")
    if h != PAIR_INIT_HASH:
        raise SystemExit(f"pair init code hash {h} is not the mainnet one")
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
