"""Prompt-injection evaluations never fetch model pricing during import."""
import os

# Process-local eval configuration; do not edit application or persistent env files.
os.environ['LITELLM_LOCAL_MODEL_COST_MAP'] = 'True'
