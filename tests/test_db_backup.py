"""Public discovery and selector surface for database backup and restore regressions.

The behavior lives in non-discoverable case modules so the slow lane retains one stable root module
and all historical tests.test_db_backup case selectors remain valid.
"""

from __future__ import annotations

import unittest

from tests.db_backup_cases import backup_cases as _backup_cases
from tests.db_backup_cases import backup_manifest_cases as _backup_manifest_cases
from tests.db_backup_cases import restore_apply_cases as _restore_apply_cases
from tests.db_backup_cases import restore_cases as _restore_cases

# Compatibility exports used by the recovery-drill helpers and fault-matrix selectors.
_LEAVE_WAL = _backup_cases._LEAVE_WAL
_HOLD_FUNNEL_LOCK = _backup_cases._HOLD_FUNNEL_LOCK
_HOLD_A_READ_TRANSACTION = _backup_cases._HOLD_A_READ_TRANSACTION
_STATUS_CLIENT = _backup_cases._STATUS_CLIENT
_SHUTDOWN_CLIENT = _backup_cases._SHUTDOWN_CLIENT
_SHARD_INTEGRITY_CLIENT = _backup_cases._SHARD_INTEGRITY_CLIENT
_start_read_transaction_holder = _backup_cases._start_read_transaction_holder
_hold_a_read_transaction = _backup_cases._hold_a_read_transaction
_direct_sql = _backup_cases._direct_sql
_EMPTY_SHA256 = _backup_cases._EMPTY_SHA256
_plane_digests = _backup_cases._plane_digests
_shard_entries = _backup_cases._shard_entries
_PlaneMixin = _backup_cases._PlaneMixin
_hold_funnel_lock = _backup_manifest_cases._hold_funnel_lock
_RestorePlanMixin = _restore_cases._RestorePlanMixin
_RESTORE_PROBE = _restore_apply_cases._RESTORE_PROBE
_immutable = _restore_apply_cases._immutable
_control_stamp = _restore_apply_cases._control_stamp
_is_valid_control = _restore_apply_cases._is_valid_control
_RestoreApplyMixin = _restore_apply_cases._RestoreApplyMixin


class DatabaseBackupTest(_backup_cases.DatabaseBackupCases):
    pass


class BackupWithoutSchemaAdvancementTest(_backup_cases.BackupWithoutSchemaAdvancementCases):
    pass


class ManifestExportWithoutSchemaAdvancementTest(
        _backup_manifest_cases.ManifestExportWithoutSchemaAdvancementCases):
    pass


class BackupManifestV2Test(_backup_manifest_cases.BackupManifestV2Cases):
    pass


class BackupShardSnapshotTest(_backup_manifest_cases.BackupShardSnapshotCases):
    pass


class RestorePlanConfinementTest(_restore_cases.RestorePlanConfinementCases):
    pass


class RestorePlanVerificationTest(_restore_cases.RestorePlanVerificationCases):
    pass


class RestorePlanShardDispositionTest(_restore_cases.RestorePlanShardDispositionCases):
    pass


class RestorePlanProcessAbsenceTest(_restore_cases.RestorePlanProcessAbsenceCases):
    pass


class RestoreApplyConfirmationTest(_restore_apply_cases.RestoreApplyConfirmationCases):
    pass


class RestoreApplyRescueGateTest(_restore_apply_cases.RestoreApplyRescueGateCases):
    pass


class RestoreApplyInterruptionTest(_restore_apply_cases.RestoreApplyInterruptionCases):
    pass


class RestoreApplyRollbackTest(_restore_apply_cases.RestoreApplyRollbackCases):
    pass


class RestoreApplyShardTest(_restore_apply_cases.RestoreApplyShardCases):
    pass


class K4RestoreCommandSurfaceTest(_restore_apply_cases.K4RestoreCommandSurfaceCases):
    pass


class RestoreRecoveryDrillSchemaAndSourceTest(
        _restore_apply_cases.RestoreRecoveryDrillSchemaAndSourceCases):
    pass


class RestoreRecoveryDrillShardAndProcessTest(
        _restore_apply_cases.RestoreRecoveryDrillShardAndProcessCases):
    pass


class RestoreRecoveryDrillInterruptionAndRollbackTest(
        _restore_apply_cases.RestoreRecoveryDrillInterruptionAndRollbackCases):
    pass


class DatabaseIntegrityTest(_restore_apply_cases.DatabaseIntegrityCases):
    pass


if __name__ == "__main__":
    unittest.main()
