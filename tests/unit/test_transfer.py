"""Exercise transfer outcomes without contacting S3."""

from unittest.mock import Mock, patch

from s3hop.config import TransferConfig
from s3hop.models import S3Location, S3Object, TransferAnalysis, TransferItem, TransferStatus
from s3hop.s3.transfer import TransferManager
from s3hop.service import TransferService


def test_destination_requires_write_access() -> None:
    source, destination = Mock(), Mock()
    with (
        patch("s3hop.service.S3ClientManager", side_effect=[source, destination]),
        patch("s3hop.service.list_objects_parallel", return_value=({}, {})),
        patch.object(TransferService, "_setup_signal_handlers"),
    ):
        TransferService(TransferConfig(quiet=True)).copy_bucket(
            "read", "s3://source/", "write", "s3://destination/"
        )
    source.validate_bucket_access.assert_called_once_with("source")
    destination.validate_bucket_access.assert_called_once_with("destination", write_access=True)


def test_transfer_outcomes(sample_s3_object: S3Object) -> None:
    source, destination = Mock(), Mock()
    item = TransferItem(sample_s3_object, "copy.txt", TransferStatus.NEW)
    analysis = TransferAnalysis(to_transfer=[item], total_transfer_size=item.source.size)
    locations = S3Location("source", ""), S3Location("destination", "")
    dry_run = TransferManager(source, destination, TransferConfig(dry_run=True))
    assert dry_run.execute_transfer(analysis, *locations).skipped_files == 1
    source.get_object_stream.assert_not_called()

    manager = TransferManager(source, destination)
    source.get_object_stream.return_value = {"Body": b"test"}
    destination.client.upload_fileobj.side_effect = lambda *args, **kw: kw["Callback"](
        item.source.size
    )
    result = manager.execute_transfer(analysis, *locations)
    assert result.extension_stats == {"txt": {"count": 1, "size": item.source.size}}
    assert manager.progress is not None
    assert manager.progress.get_state().processed_bytes == item.source.size

    source.get_object_stream.side_effect = OSError("download failed")
    failed = manager.execute_transfer(analysis, *locations)
    assert failed.failed_files == 1
    assert failed.failed_transfers[0].error_message == "download failed"
