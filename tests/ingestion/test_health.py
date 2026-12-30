"""Health records: HL7 v2, DICOM header, FHIR JSON. Off by default; no PHI in errors."""

import io

import pytest
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import UID, ExplicitVRLittleEndian

from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.health import health_parsers
from substantiate.ingestion.parsers.structured import StructuredParser
from substantiate.ingestion.sniff import UnsupportedUpload, check_upload, sniff

HL7 = (
    b"MSH|^~\\&|APP|FAC|||20240101||ADT^A01|123|P|2.5\r"
    b"PID|1||555^^^HOSP||Doe^John||19800101|M\r"
    b"PV1|1|I|WARD"
)


def _dicom_bytes() -> bytes:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = UID("1.2.840.10008.5.1.4.1.1.7")
    meta.MediaStorageSOPInstanceUID = UID("1.2.3.4")
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(io.BytesIO(), Dataset(), file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName = "Doe^Jane"
    ds.PatientID = "12345"
    ds.Modality = "CT"
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = UID("1.2.3.4")
    buffer = io.BytesIO()
    ds.save_as(buffer)
    return buffer.getvalue()


FHIR = b'{"resourceType": "Patient", "name": [{"family": "Doe"}]}'


def test_switch_off_registers_no_health_parser():
    assert health_parsers(False) == []
    assert {p.extensions for p in health_parsers(True)} == {
        frozenset({".hl7"}),
        frozenset({".dcm"}),
    }


def test_hl7_fields_are_addressed_by_segment_and_number():
    texts = [e.text for e in health_parsers(True)[0].parse(HL7, "adt.hl7")]
    assert "MSH-3 = APP" in texts
    assert "MSH-9 = ADT^A01" in texts
    assert "PID-5 = Doe^John" in texts
    assert "PV1-2 = I" in texts


def test_hl7_message_without_msh_is_refused_without_echoing_content():
    bad = b"PID|1||555||Doe^John\r"
    with pytest.raises(ParseError) as caught:
        health_parsers(True)[0].parse(bad, "bad.hl7")
    assert "Doe" not in str(caught.value)
    assert "MSH" in str(caught.value)


def test_dicom_header_values_are_read_by_tag_and_keyword():
    texts = [e.text for e in health_parsers(True)[1].parse(_dicom_bytes(), "ct.dcm")]
    assert "(0010,0010) PatientName = Doe^Jane" in texts
    assert "(0010,0020) PatientID = 12345" in texts
    assert "(0008,0060) Modality = CT" in texts


@pytest.mark.filterwarnings("ignore:End of file reached")
def test_damaged_dicom_error_has_no_cause_chained():
    damaged = b"\0" * 128 + b"DICM" + b"\xff" * 40
    with pytest.raises(ParseError) as caught:
        health_parsers(True)[1].parse(damaged, "bad.dcm")
    assert caught.value.__cause__ is None
    assert "Doe" not in str(caught.value)


def test_fhir_is_refused_when_health_records_are_off():
    with pytest.raises(ParseError, match="health records are off"):
        StructuredParser().parse(FHIR, "patient.json")


def test_fhir_reads_field_paths_when_health_records_are_on():
    texts = [
        e.text
        for e in StructuredParser(health_records=True).parse(FHIR, "patient.json")
    ]
    assert "/resourceType = Patient" in texts
    assert "/name/0/family = Doe" in texts


def test_ordinary_json_is_unaffected_by_the_switch():
    elements = StructuredParser().parse(b'{"price": 12}', "prices.json")
    assert [e.text for e in elements] == ["/price = 12"]


def test_sniffer_recognises_dicom_and_checks_declared_type():
    assert sniff(_dicom_bytes()) == "dicom"
    assert check_upload("ct.dcm", _dicom_bytes()) == "dicom"
    with pytest.raises(UnsupportedUpload):
        check_upload("ct.txt", _dicom_bytes())
