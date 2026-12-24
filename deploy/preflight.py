SOURCE = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
HOST_RESERVE = 80


def budget(services):
    hard = 0
    spill = 0
    for name, service in services.items():
        limit = int(service["mem_limit"])
        reserved = int(service["mem_reservation"])
        combined = int(service["memswap_limit"])
        if not 0 < reserved <= limit <= combined:
            raise ValueError("Invalid memory limits for " + name)
        hard += limit
        spill += combined - limit
    return hard // MIB + HOST_RESERVE, spill // MIB


def read_memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemAvailable", "MemTotal", "SwapFree", "SwapTotal"):
            values[key] = int(value.split()[0]) // 1024
    pressure = Path("/proc/pressure/memory")
    stalls = {}
    if pressure.exists():
        for line in pressure.read_text().splitlines():
            kind, average, *_ = line.split()
            stalls[kind] = float(average.split("=")[1])
    return values, stalls


def pressure_high(stalls):
    return stalls.get("some", 0) >= 20 or stalls.get("full", 0) >= 10


def capacity_errors(services, memory, stalls, stage=False, check_pressure=True):
    required, spill = budget(services)
    if stage:
        # Import and the standalone, capped database task run without the stack.
        required, spill = HOST_RESERVE + 112, 64
    available = memory["MemAvailable"]
    print(
        f"RAM available {available}/{memory['MemTotal']} MiB, required {required} MiB "
        f"including {HOST_RESERVE} MiB headroom. Swap free {memory['SwapFree']}/{memory['SwapTotal']} MiB."
    )
    errors = []