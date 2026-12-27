"""The KLARF 1.2 importer, on the invented sample inspection."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from dev.demo.make_wafer_samples import defects, main as make_samples
from dev.packs.semiconductors.importers.klarf import KlarfImporter


def test_the_sample_defects_are_placed_back_in_millimetres(tmp_path: Path) -> None:
    read = KlarfImporter().read(str(make_samples(tmp_path) / "defects_W02.klarf"))
    np.testing.assert_allclose(read.frame[["x_mm", "y_mm"]].to_numpy(), defects(), atol=1e-5)
    assert read.frame["Wafer"].unique().tolist() == ["W02"] and "CLASSNUMBER" in read.frame.columns
    assert read.metadata["Wafer diameter (mm)"] == 300 and read.metadata["Die width (mm)"] == 10 and not read.notes


HEAD = ('FileVersion 1 2;\nLotID "L";\nDiePitch 1000 2000;\nDefectRecordSpec 7 DEFECTID XREL YREL XINDEX '
        'YINDEX IMAGECOUNT IMAGELIST ;\n')


def test_two_wafers_the_centre_and_image_lists(tmp_path: Path) -> None:
    path = tmp_path / "a.klarf"
    path.write_text(HEAD + 'WaferID "1";\nSampleCenterLocation 500 0;\nDefectList\n 1 0 0 1 1 2 7 0 8 0\n'
                    ' 2 100 0 0 0 0;\nWaferID "2";\nDefectList\n 1 0 0 2 0 0;\nEndOfFile;\n')
    frame = KlarfImporter().read(str(path)).frame
    assert frame["Wafer"].tolist() == ["1", "1", "2"]
    assert frame["x_mm"].tolist() == [0.5, -0.4, 2.0] and frame["y_mm"].tolist() == [2.0, 0.0, 0.0]


def test_a_cut_file_says_so_and_other_files_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.klarf"
    path.write_text(HEAD + "DefectList\n 1 0 0 1 1 0\n 2 100")
    read = KlarfImporter().read(str(path))
    assert len(read.frame) == 1 and len(read.notes) == 2
    path.write_text("Record FileRecord \"1.8\" {}")
    with pytest.raises(ValueError, match="1.8"):
        KlarfImporter().read(str(path))
    path.write_text("x,y\n")
    with pytest.raises(ValueError, match="KLARF"):
        KlarfImporter().read(str(path))


def test_the_wafer_size_in_millimetres_and_a_centre_for_every_wafer(tmp_path: Path) -> None:
    path = tmp_path / "a.klarf"
    path.write_text(HEAD + 'SampleSize 1 200;\nSampleCenterLocation 500 0;\nWaferID "1";\nDefectList\n 1 0 0 1 0 0;\n'
                    'WaferID "2";\nDefectList\n 1 0 0 2 0 0;\nEndOfFile;\n')
    read = KlarfImporter().read(str(path))
    assert read.metadata["Wafer diameter (mm)"] == 200 and read.frame["x_mm"].tolist() == [0.5, 1.5]
