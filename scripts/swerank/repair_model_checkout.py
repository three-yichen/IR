"""Repair a local SweRankEmbed-Small checkout so it loads without huggingface.co.

Why this is needed: the model's config.json resolves AutoConfig/AutoModel to
`Snowflake/snowflake-arctic-embed-m-long--<module>`, but the local snapshot ships only
`modeling_hf_nomic_bert.py`. On a machine without HF access loading fails.

This script (1) writes the missing `configuration_hf_nomic_bert.py` inside the model
directory and (2) rewrites `auto_map` to those local files, keeping a `config.json.orig`
backup. Weights and modeling code are untouched.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

CONFIG_MODULE = '''"""Local reconstruction of the Snowflake nomic-bert configuration module.

`NomicBertConfig` subclasses `GPT2Config` because `NomicBertPreTrainedModel.__init__`
asserts `isinstance(config, GPT2Config)`. Every architectural value comes from the
checkpoint `config.json`.
"""

from transformers import GPT2Config


class NomicBertConfig(GPT2Config):
    model_type = "nomic_bert"

    def __init__(
        self,
        dense_seq_output=True,
        fused_bias_fc=False,
        fused_dropout_add_ln=False,
        mlp_fc1_bias=False,
        mlp_fc2_bias=False,
        n_inner=3072,
        pad_vocab_size_multiple=1,
        parallel_block=False,
        parallel_block_tied_norm=False,
        prenorm=False,
        qkv_proj_bias=False,
        reorder_and_upcast_attn=False,
        rotary_emb_base=1000,
        rotary_emb_fraction=1.0,
        rotary_emb_interleaved=False,
        rotary_emb_scale_base=None,
        rotary_scaling_factor=None,
        use_flash_attn=False,
        use_xentropy=False,
        window_size=None,
        num_heads_kv=None,
        max_trained_positions=2048,
        num_labels=2,
        problem_type=None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.dense_seq_output = dense_seq_output
        self.fused_bias_fc = fused_bias_fc
        self.fused_dropout_add_ln = fused_dropout_add_ln
        self.mlp_fc1_bias = mlp_fc1_bias
        self.mlp_fc2_bias = mlp_fc2_bias
        self.n_inner = n_inner
        self.pad_vocab_size_multiple = pad_vocab_size_multiple
        self.parallel_block = parallel_block
        self.parallel_block_tied_norm = parallel_block_tied_norm
        self.prenorm = prenorm
        self.qkv_proj_bias = qkv_proj_bias
        self.reorder_and_upcast_attn = reorder_and_upcast_attn
        self.rotary_emb_base = rotary_emb_base
        self.rotary_emb_fraction = rotary_emb_fraction
        self.rotary_emb_interleaved = rotary_emb_interleaved
        self.rotary_emb_scale_base = rotary_emb_scale_base
        self.rotary_scaling_factor = rotary_scaling_factor
        self.use_flash_attn = use_flash_attn
        self.use_xentropy = use_xentropy
        self.window_size = window_size
        self.num_heads_kv = num_heads_kv or self.n_head
        self.max_trained_positions = max_trained_positions
        self.num_labels = num_labels
        self.problem_type = problem_type
'''


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    args = parser.parse_args()

    model_dir = args.model_dir
    module_path = model_dir / "configuration_hf_nomic_bert.py"
    module_path.write_text(CONFIG_MODULE)

    config_path = model_dir / "config.json"
    backup = model_dir / "config.json.orig"
    if not backup.exists():
        shutil.copy2(config_path, backup)
    config = json.loads(config_path.read_text())
    config["auto_map"] = {
        "AutoConfig": "configuration_hf_nomic_bert.NomicBertConfig",
        "AutoModel": "modeling_hf_nomic_bert.NomicBertModel",
    }
    config_path.write_text(json.dumps(config, indent=2))
    print(f"wrote {module_path} and patched {config_path} (backup: {backup})")


if __name__ == "__main__":
    main()
