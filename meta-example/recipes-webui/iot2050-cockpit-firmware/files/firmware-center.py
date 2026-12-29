#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Private JSON adapter between Cockpit and the BSP firmware service."""

import argparse
import json
import sys
import uuid

import grpc
from google.protobuf.json_format import MessageToDict

sys.path.insert(0, '/usr/share/iot2050/fwu')
from fwu_client import FirmwareStub, INSPECT_TIMEOUT, NAMES, RPC_TIMEOUT, TARGETS, channel, pb
from staging import FirmwareError, StagingStore
from device_info import device_info


def task(status):
    result = {
        'id': status.operation_id,
        'backend': NAMES[status.target],
        'operation': 'rollback' if status.rollback else 'update',
        'state': pb.OperationState.Name(status.state).lower(),
        'phase': status.stage,
        'progress_message': status.message,
        'result': {'reboot_required': status.reboot_required},
    }
    if status.state in (pb.FAILED, pb.INTERRUPTED):
        message = status.message
        if any(item.state == pb.SUCCEEDED for item in status.components):
            message += ' Partial update: some chips were written successfully.'
        result['error'] = {'code': status.code, 'message': message}
    return result


def dispatch(stub, store, args):
    if args.action == 'capabilities':
        caps = stub.GetCapabilities(pb.Empty(), timeout=RPC_TIMEOUT)
        return [{'backend': NAMES[t], 'available': True,
                 'default_package': caps.default_package if t == pb.SYSTEM else ''}
                for t in caps.targets]
    if args.action == 'task':
        return task(stub.GetStatus(pb.StatusRequest(operation_id=args.subject), timeout=RPC_TIMEOUT))

    target = TARGETS[args.subject]
    payload = json.loads(args.payload)
    if not isinstance(payload, dict):
        raise ValueError('Invalid payload')
    slot = int(payload.get('slot', 0))
    tokens = []
    images = []
    for key, component in [('token', pb.COMPONENT_DEFAULT), ('firmware_a', pb.CHIP_A),
                           ('firmware_b', pb.CHIP_B)]:
        token = payload.get(key)
        if token:
            path, _ = store.resolve(token)
            tokens.append(token)
            images.append(pb.FirmwareImage(component=component, path=str(path)))
    if target == pb.EIO_CONTROLLER and images:
        raise ValueError('Only bundled controller firmware is supported by Firmware Center')
    if args.action == 'inspect':
        request = pb.InspectRequest(target=target, slot=slot, images=images, rollback=args.rollback)
        try:
            reply = stub.Inspect(request, timeout=INSPECT_TIMEOUT)
        except grpc.RpcError as error:
            if args.rollback and error.details() == 'No rollback firmware exists':
                return {'available': False}
            raise
        if args.rollback:
            return {'available': reply.rollback_available}
        if target == pb.EIO_MODULE:
            slots = [MessageToDict(item) for item in reply.slots if item.available]
            if slot:
                return slots[0] if slots else {'available': False}
            return {'slots': slots}
        details = MessageToDict(reply, preserving_proto_field_name=True)
        if target == pb.EIO_CONTROLLER and not reply.integrity:
            raise ValueError(reply.message or 'Bundled firmware unavailable')
        if payload.get('device_info'):
            details['device_info'] = device_info()
        return details

    key = args.id or str(uuid.uuid4())
    if args.action == 'rollback':
        if target != pb.SYSTEM:
            raise ValueError('Only system firmware supports rollback')
        stream = stub.Rollback(pb.RollbackRequest(operation_id=key), timeout=30)
    else:
        if target == pb.EIO_MODULE:
            # The web workflow only offers supported, configured signal modules.
            info = stub.Inspect(pb.InspectRequest(target=target, slot=slot), timeout=INSPECT_TIMEOUT)
            if not slot or not any(item.available for item in info.slots):
                raise ValueError('Module is unavailable or has been removed')
        request = pb.UpdateRequest(operation_id=key, target=target, slot=slot, images=images)
        stream = stub.Update(request, timeout=30)
    # Once acknowledged, FWU owns private copies and keeps running without us.
    try:
        accepted = next(stream)
    finally:
        stream.cancel()
    for token in set(tokens):
        try:
            store.delete(token)
        except (FirmwareError, OSError):
            pass  # GC handles leftover uploads independently of this operation.
    return task(accepted)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['capabilities', 'inspect', 'start', 'rollback',
                                           'task', 'stage', 'staging-delete', 'staging-gc'])
    parser.add_argument('subject', nargs='?')
    parser.add_argument('--rollback', action='store_true')
    parser.add_argument('--payload', default='{}')
    parser.add_argument('--id')
    parser.add_argument('--name')
    args = parser.parse_args()
    store = StagingStore()
    try:
        if args.action == 'stage':
            data = store.import_file(args.subject, args.name)
        elif args.action == 'staging-delete':
            data = store.delete(args.subject)
        elif args.action == 'staging-gc':
            data = store.gc()
        else:
            with channel() as connection:
                data = dispatch(FirmwareStub(connection), store, args)
        response = {'ok': True, 'data': data}
    except grpc.RpcError as error:
        response = {'ok': False, 'error': {'code': error.code().name, 'message': error.details()}}
    except (OSError, TypeError, ValueError, KeyError, FirmwareError, StopIteration) as error:
        response = {'ok': False, 'error': {'code': 'client-error', 'message': str(error)}}
    print(json.dumps(response))


if __name__ == '__main__':
    main()
