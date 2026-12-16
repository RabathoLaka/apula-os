"""In-memory standard streams and process exit for Apula's iOS ARM64 guest."""

from dataclasses import dataclass
from unicorn import UC_HOOK_INTR, UcError
from unicorn.arm64_const import (
    UC_ARM64_REG_NZCV, UC_ARM64_REG_PC, UC_ARM64_REG_X0,
    UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X16,
)

SVC = bytes.fromhex("011000d4")  # AArch64 svc #0x80
CARRY = 1 << 29
IO_LIMIT = 256 * 1024


@dataclass(frozen=True)
class GuestResult:
    returned: bool
    status: int
    stdout: bytes
    stderr: bytes


class DarwinProcess:
    """Guest calls are handled in memory; none are forwarded to the host."""

    def __init__(self, stdin: bytes = b""):
        if len(stdin) > IO_LIMIT:
            raise ValueError("Guest input exceeds the I/O budget")
        self.stdin = stdin
        self.stdin_at = 0
        self.stdout = bytearray()
        self.stderr = bytearray()
        self.exit_status = None
        self.fault = None

    def install(self, machine):
        machine.hook_add(UC_HOOK_INTR, self._on_trap)

    def result(self, machine) -> GuestResult:
        returned = self.exit_status is None
        return GuestResult(
            returned,
            machine.reg_read(UC_ARM64_REG_X0) if returned else self.exit_status,
            bytes(self.stdout),
            bytes(self.stderr),
        )

    def _reply(self, machine, value, failed=False):
        flags = machine.reg_read(UC_ARM64_REG_NZCV)
        machine.reg_write(UC_ARM64_REG_NZCV, (flags | CARRY) if failed else (flags & ~CARRY))
        machine.reg_write(UC_ARM64_REG_X0, value)

    def _on_trap(self, machine, _interrupt, _data):
        pc = machine.reg_read(UC_ARM64_REG_PC)
        try:
            valid = pc >= 4 and bytes(machine.mem_read(pc - 4, 4)) == SVC
        except UcError:
            valid = False
        if not valid:
            self.fault = "Unsupported guest trap"
            machine.emu_stop()
            return
        call = machine.reg_read(UC_ARM64_REG_X16)
        arg = machine.reg_read(UC_ARM64_REG_X0)
        if call == 1:  # exit
            self.exit_status = arg & 0xFF
            machine.emu_stop()
        elif call == 20:  # synthetic PID, not the host's PID
            self._reply(machine, 1)
        elif call in (3, 4):
            address = machine.reg_read(UC_ARM64_REG_X1)
            length = machine.reg_read(UC_ARM64_REG_X2)
            try:
                self._read(machine, arg, address, length) if call == 3 else self._write(machine, arg, address, length)
            except UcError:
                self._reply(machine, 14, failed=True)  # EFAULT
        else:
            self._reply(machine, 78, failed=True)  # ENOSYS on Darwin

    def _read(self, machine, fd, address, length):
        if fd != 0:
            return self._reply(machine, 9, failed=True)  # EBADF
        amount = min(length, len(self.stdin) - self.stdin_at)
        if amount:
            self._check_range(machine, address, amount, 2)
            machine.mem_write(address, self.stdin[self.stdin_at : self.stdin_at + amount])
            self.stdin_at += amount
        self._reply(machine, amount)

    def _write(self, machine, fd, address, length):
        if fd not in (1, 2):
            return self._reply(machine, 9, failed=True)
        if length > IO_LIMIT - len(self.stdout) - len(self.stderr):
            return self._reply(machine, 27, failed=True)  # EFBIG
        if length:
            self._check_range(machine, address, length, 1)
            stream = self.stdout if fd == 1 else self.stderr
            stream.extend(machine.mem_read(address, length))
        self._reply(machine, length)

    @staticmethod
    def _check_range(machine, address, length, permission):
        from unicorn import UC_ERR_READ_PROT, UC_ERR_WRITE_PROT
        end = address + length
        cursor = address
        for lo, hi, prot in sorted(machine.mem_regions()):
            if lo <= cursor <= hi and prot & permission:
                cursor = min(hi + 1, end)
                if cursor == end:
                    return
        raise UcError(UC_ERR_READ_PROT if permission == 1 else UC_ERR_WRITE_PROT)
