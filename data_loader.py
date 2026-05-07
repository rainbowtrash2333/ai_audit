import logging

import pandas as pd

logger = logging.getLogger(__name__)

REQUIRED_AUDIT_COLS = ["audit_question", "audit_type", "audit_content", "audit_keywords"]
REQUIRED_PROJECT_COLS = ["audit_type", "kb_id", "name"]


def _check_columns(df: pd.DataFrame, required: list[str], file_path: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"File {file_path!r} missing columns: {missing}")


def load_audit_prompts(file_path: str) -> pd.DataFrame:
    logger.info(f"Loading audit prompts: {file_path}")
    df = pd.read_excel(file_path)
    _check_columns(df, REQUIRED_AUDIT_COLS, file_path)
    logger.info(f"Loaded {len(df)} audit prompts")
    return df


def load_projects(file_path: str) -> pd.DataFrame:
    logger.info(f"Loading projects: {file_path}")
    df = pd.read_excel(file_path)
    _check_columns(df, REQUIRED_PROJECT_COLS, file_path)
    logger.info(f"Loaded {len(df)} projects")
    return df
