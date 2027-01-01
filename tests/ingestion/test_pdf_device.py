"""Docling runs on CPU: on CUDA its table model failed on every table."""

from docling.datamodel.accelerator_options import AcceleratorDevice
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions

from substantiate.ingestion.parsers.pdf import _converter


def test_pdf_pipeline_is_pinned_to_cpu() -> None:
    converter = _converter()
    options = converter.format_to_options[InputFormat.PDF].pipeline_options
    assert isinstance(options, PdfPipelineOptions)
    assert options.accelerator_options.device == AcceleratorDevice.CPU
