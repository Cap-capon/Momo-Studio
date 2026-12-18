"""ONNX-Export eines Checkpoints in einem eigenen Prozess ohne GPU (runner.MomoRunner.policy_params_fn).
  python -m playground.momo.onnx_cpu <parameter.pkl> <ziel.onnx>"""
import pickle
import sys

from playground.common.export_onnx import export_onnx


def main():
    params, action_size, ppo_params, obs_size = pickle.load(open(sys.argv[1], "rb"))
    export_onnx(params, action_size, ppo_params, obs_size, output_path=sys.argv[2])


if __name__ == "__main__":
    main()
