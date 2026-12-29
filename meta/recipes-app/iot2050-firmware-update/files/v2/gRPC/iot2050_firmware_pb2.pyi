from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from typing import ClassVar as _ClassVar, Iterable as _Iterable, Mapping as _Mapping, Optional as _Optional, Union as _Union

CHIP_A: Component
CHIP_B: Component
COMPONENT_DEFAULT: Component
DESCRIPTOR: _descriptor.FileDescriptor
EIO_CONTROLLER: Target
EIO_MODULE: Target
FAILED: OperationState
INTERRUPTED: OperationState
RUNNING: OperationState
STATE_UNSPECIFIED: OperationState
SUCCEEDED: OperationState
SYSTEM: Target
TARGET_UNSPECIFIED: Target

class Capabilities(_message.Message):
    __slots__ = ["default_package", "targets"]
    DEFAULT_PACKAGE_FIELD_NUMBER: _ClassVar[int]
    TARGETS_FIELD_NUMBER: _ClassVar[int]
    default_package: str
    targets: _containers.RepeatedScalarFieldContainer[Target]
    def __init__(self, targets: _Optional[_Iterable[_Union[Target, str]]] = ..., default_package: _Optional[str] = ...) -> None: ...

class ComponentResult(_message.Message):
    __slots__ = ["component", "message", "state"]
    COMPONENT_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    component: Component
    message: str
    state: OperationState
    def __init__(self, component: _Optional[_Union[Component, str]] = ..., state: _Optional[_Union[OperationState, str]] = ..., message: _Optional[str] = ...) -> None: ...

class Empty(_message.Message):
    __slots__ = []
    def __init__(self) -> None: ...

class FirmwareImage(_message.Message):
    __slots__ = ["component", "path"]
    COMPONENT_FIELD_NUMBER: _ClassVar[int]
    PATH_FIELD_NUMBER: _ClassVar[int]
    component: Component
    path: str
    def __init__(self, component: _Optional[_Union[Component, str]] = ..., path: _Optional[str] = ...) -> None: ...

class History(_message.Message):
    __slots__ = ["operations"]
    OPERATIONS_FIELD_NUMBER: _ClassVar[int]
    operations: _containers.RepeatedCompositeFieldContainer[OperationStatus]
    def __init__(self, operations: _Optional[_Iterable[_Union[OperationStatus, _Mapping]]] = ...) -> None: ...

class InspectRequest(_message.Message):
    __slots__ = ["images", "rollback", "slot", "target"]
    IMAGES_FIELD_NUMBER: _ClassVar[int]
    ROLLBACK_FIELD_NUMBER: _ClassVar[int]
    SLOT_FIELD_NUMBER: _ClassVar[int]
    TARGET_FIELD_NUMBER: _ClassVar[int]
    images: _containers.RepeatedCompositeFieldContainer[FirmwareImage]
    rollback: bool
    slot: int
    target: Target
    def __init__(self, target: _Optional[_Union[Target, str]] = ..., images: _Optional[_Iterable[_Union[FirmwareImage, _Mapping]]] = ..., slot: _Optional[int] = ..., rollback: bool = ...) -> None: ...

class Inspection(_message.Message):
    __slots__ = ["actual_sha256", "bundled_version", "current_version", "firmware_name", "integrity", "message", "rollback_available", "slots", "status", "status_code", "target", "target_board", "target_version", "update_needed"]
    ACTUAL_SHA256_FIELD_NUMBER: _ClassVar[int]
    BUNDLED_VERSION_FIELD_NUMBER: _ClassVar[int]
    CURRENT_VERSION_FIELD_NUMBER: _ClassVar[int]
    FIRMWARE_NAME_FIELD_NUMBER: _ClassVar[int]
    INTEGRITY_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    ROLLBACK_AVAILABLE_FIELD_NUMBER: _ClassVar[int]
    SLOTS_FIELD_NUMBER: _ClassVar[int]
    STATUS_CODE_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    TARGET_BOARD_FIELD_NUMBER: _ClassVar[int]
    TARGET_FIELD_NUMBER: _ClassVar[int]
    TARGET_VERSION_FIELD_NUMBER: _ClassVar[int]
    UPDATE_NEEDED_FIELD_NUMBER: _ClassVar[int]
    actual_sha256: str
    bundled_version: str
    current_version: str
    firmware_name: str
    integrity: bool
    message: str
    rollback_available: bool
    slots: _containers.RepeatedCompositeFieldContainer[Slot]
    status: str
    status_code: int
    target: Target
    target_board: str
    target_version: str
    update_needed: bool
    def __init__(self, target: _Optional[_Union[Target, str]] = ..., firmware_name: _Optional[str] = ..., target_version: _Optional[str] = ..., target_board: _Optional[str] = ..., rollback_available: bool = ..., slots: _Optional[_Iterable[_Union[Slot, _Mapping]]] = ..., current_version: _Optional[str] = ..., bundled_version: _Optional[str] = ..., actual_sha256: _Optional[str] = ..., integrity: bool = ..., update_needed: bool = ..., status: _Optional[str] = ..., status_code: _Optional[int] = ..., message: _Optional[str] = ...) -> None: ...

class OperationStatus(_message.Message):
    __slots__ = ["code", "components", "finished_at", "message", "operation_id", "reboot_required", "rollback", "slot", "stage", "started_at", "state", "target"]
    CODE_FIELD_NUMBER: _ClassVar[int]
    COMPONENTS_FIELD_NUMBER: _ClassVar[int]
    FINISHED_AT_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    OPERATION_ID_FIELD_NUMBER: _ClassVar[int]
    REBOOT_REQUIRED_FIELD_NUMBER: _ClassVar[int]
    ROLLBACK_FIELD_NUMBER: _ClassVar[int]
    SLOT_FIELD_NUMBER: _ClassVar[int]
    STAGE_FIELD_NUMBER: _ClassVar[int]
    STARTED_AT_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    TARGET_FIELD_NUMBER: _ClassVar[int]
    code: str
    components: _containers.RepeatedCompositeFieldContainer[ComponentResult]
    finished_at: int
    message: str
    operation_id: str
    reboot_required: bool
    rollback: bool
    slot: int
    stage: str
    started_at: int
    state: OperationState
    target: Target
    def __init__(self, operation_id: _Optional[str] = ..., target: _Optional[_Union[Target, str]] = ..., state: _Optional[_Union[OperationState, str]] = ..., stage: _Optional[str] = ..., code: _Optional[str] = ..., message: _Optional[str] = ..., slot: _Optional[int] = ..., reboot_required: bool = ..., components: _Optional[_Iterable[_Union[ComponentResult, _Mapping]]] = ..., started_at: _Optional[int] = ..., finished_at: _Optional[int] = ..., rollback: bool = ...) -> None: ...

class RollbackRequest(_message.Message):
    __slots__ = ["backup_dir", "operation_id"]
    BACKUP_DIR_FIELD_NUMBER: _ClassVar[int]
    OPERATION_ID_FIELD_NUMBER: _ClassVar[int]
    backup_dir: str
    operation_id: str
    def __init__(self, operation_id: _Optional[str] = ..., backup_dir: _Optional[str] = ...) -> None: ...

class Slot(_message.Message):
    __slots__ = ["available", "mlfb", "slot", "status"]
    AVAILABLE_FIELD_NUMBER: _ClassVar[int]
    MLFB_FIELD_NUMBER: _ClassVar[int]
    SLOT_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    available: bool
    mlfb: str
    slot: int
    status: str
    def __init__(self, slot: _Optional[int] = ..., mlfb: _Optional[str] = ..., status: _Optional[str] = ..., available: bool = ...) -> None: ...

class StatusRequest(_message.Message):
    __slots__ = ["operation_id"]
    OPERATION_ID_FIELD_NUMBER: _ClassVar[int]
    operation_id: str
    def __init__(self, operation_id: _Optional[str] = ...) -> None: ...

class SystemOptions(_message.Message):
    __slots__ = ["backup_dir", "force", "no_backup", "no_verify", "preserve_list", "reset"]
    BACKUP_DIR_FIELD_NUMBER: _ClassVar[int]
    FORCE_FIELD_NUMBER: _ClassVar[int]
    NO_BACKUP_FIELD_NUMBER: _ClassVar[int]
    NO_VERIFY_FIELD_NUMBER: _ClassVar[int]
    PRESERVE_LIST_FIELD_NUMBER: _ClassVar[int]
    RESET_FIELD_NUMBER: _ClassVar[int]
    backup_dir: str
    force: bool
    no_backup: bool
    no_verify: bool
    preserve_list: _containers.RepeatedScalarFieldContainer[str]
    reset: bool
    def __init__(self, force: bool = ..., reset: bool = ..., preserve_list: _Optional[_Iterable[str]] = ..., no_backup: bool = ..., backup_dir: _Optional[str] = ..., no_verify: bool = ...) -> None: ...

class UpdateRequest(_message.Message):
    __slots__ = ["images", "operation_id", "slot", "system_options", "target"]
    IMAGES_FIELD_NUMBER: _ClassVar[int]
    OPERATION_ID_FIELD_NUMBER: _ClassVar[int]
    SLOT_FIELD_NUMBER: _ClassVar[int]
    SYSTEM_OPTIONS_FIELD_NUMBER: _ClassVar[int]
    TARGET_FIELD_NUMBER: _ClassVar[int]
    images: _containers.RepeatedCompositeFieldContainer[FirmwareImage]
    operation_id: str
    slot: int
    system_options: SystemOptions
    target: Target
    def __init__(self, operation_id: _Optional[str] = ..., target: _Optional[_Union[Target, str]] = ..., images: _Optional[_Iterable[_Union[FirmwareImage, _Mapping]]] = ..., slot: _Optional[int] = ..., system_options: _Optional[_Union[SystemOptions, _Mapping]] = ...) -> None: ...

class Target(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = []

class Component(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = []

class OperationState(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = []
