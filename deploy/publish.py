"""Upload a staged snapshot (deploy/stage.py) to a Hugging Face Docker Space.

    python deploy/publish.py <staged_dir> [space_name]

Uses the token saved by `huggingface_hub.login()` (or HF_TOKEN); never prints it.
"""
import sys

from huggingface_hub import HfApi, whoami


def main(folder: str, name: str = "civicpulse") -> None:
    user = whoami()["name"]
    repo = f"{user}/{name}"
    api = HfApi()
    api.create_repo(repo, repo_type="space", space_sdk="docker", exist_ok=True)
    api.upload_folder(folder_path=folder, repo_id=repo, repo_type="space", commit_message="Deploy snapshot",
                      ignore_patterns=["node_modules/**", "**/node_modules/**", "apps/web/dist/**", "**/__pycache__/**",
                                       "*.db", "*.db-*", ".secret", "**/.secret", ".env", "**/.env"],
                      delete_patterns=["*"])
    sub = f"{user}-{name}".lower().replace("_", "-").replace(".", "-")
    print(f"space: https://huggingface.co/spaces/{repo}\napp:   https://{sub}.hf.space")


if __name__ == "__main__":
    main(*sys.argv[1:])
