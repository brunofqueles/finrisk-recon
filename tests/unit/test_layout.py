"""Prova o layout da ADR-0008: `recon` é importado de `src/recon/`, sem instalação."""

from pathlib import Path

import recon


def test_recon_is_imported_from_src():
    assert Path(recon.__file__).parts[-3:] == ("src", "recon", "__init__.py")
