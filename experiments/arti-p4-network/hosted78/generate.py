"""#078: generate the two Hosted SDIO variants from the pinned esp-hosted-mcu
235aca9 sources and install them into an isolated copy of the #055 channel lab.

count  original Hosted logic plus the #078 counters (no behaviour change)
fix    counters, plus
       * no SDIO mode TLV while the host streams: staging stays dynamic, with
         an upper bound; a read that fits no buffer is drained and dropped
         instead of being skipped for good,
       * upstream 200b5f5 (SDIO CRC recovery), applied unchanged,
       * the #070 Hosted RPC lifetime correction (rxdiag/hosted-lifetime.patch).

Every input is hash-checked and every edit is anchored to exactly one match.
The shared ESP-IDF and the managed component in the lab stay unchanged; CMake
substitutes the generated copies only when H78_VARIANT is set.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RXDIAG = HERE.parent / "rxdiag"
HOSTED = "managed_components/espressif__esp_hosted"
NETWORK_SHA = "493fc6a3f95c8d8fbd8854391197bfc8c85a344c95cef5c61889c275b391d1d9"
CMAKE_SHA = "bb55b23d364dedb699b8e0ebd51fabb103d4060bc953cf0eb755db2944c074fb"
# Accepted source labs by their network.c digest: the #055 channel lab and the
# #060 held/linger stress lab (the #076 stress images). Project CMakeLists
# digest and the members copied from the lab root.
SOURCE_LABS = {
    NETWORK_SHA: (CMAKE_SHA, ("channel.a", "sdkconfig-channel")),
    "a215dedda49826e55a4ae70adfb58500c9d413dc6f18b82958643572ec03c7df": (
        "25a38d91f111c1c09a7e366bdca33ce87d3ba1c07dcd17fa0f5f33d6d05e51db",
        ("held.a", "linger.a", "sdkconfig-held", "sdkconfig-linger")),
}
CRC_PATCH = HERE / "crc-200b5f5.patch"
STAGING_MAX = 32 * 1024
INCLUDE = 'include("${CMAKE_CURRENT_SOURCE_DIR}/main/h78/overlay.cmake")'


def lf(data):
    return data.replace(b"\r\n", b"\n")


def sub(text, old, new, *, count=1):
    found = text.count(old)
    if found != count:
        raise ValueError(f"anchor found {found} times, expected {count}: {old[:70]!r}")
    return text.replace(old, new)


def read_pinned(hosted, rel):
    data = lf((hosted / rel).read_bytes())
    want = json.loads((HERE / "pins.json").read_bytes())["input"][Path(rel).name]
    if sha256(data).hexdigest() != want:
        raise ValueError("unexpected pinned Hosted source " + rel)
    return data


# ------------------------------------------------------------------ SDIO bus

COUNTERS = """static uint32_t sdio_rx_byte_count = 0;

/* #078 receive and transmit counters, read by h78_sdio_stats(). */
#include "h78.h"
static struct h78_stats h78_s;
static uint8_t h78_skipped_once;
static inline void h78_skip(uint32_t len)
{
	if (!h78_skipped_once) {
		h78_skipped_once = 1;
		h78_s.first_skip = len;
	}
	h78_s.skipped++;
}
void h78_sdio_stats(struct h78_stats *out)
{
	*out = h78_s;
}
"""

FIX_GET_BUFFER_OLD = """		if (*buf) {
			eh_host_port_dma_free(*buf);
			*buf = NULL;
			double_buf.buffer[index].buf_size = 0;
		}
		*buf = (uint8_t *)eh_host_port_dma_alloc_aligned(len, HOSTED_MEM_ALIGNMENT);
		if (!*buf) {
			ESP_LOGW(TAG, "dma_alloc(%lu) failed; dropping read",
			         (unsigned long)len);
			return NULL;
		}
		double_buf.buffer[index].buf_size = len;"""

FIX_GET_BUFFER_NEW = """		/* #078: bounded growth. Allocate the replacement first, so a failed
		 * or refused grow keeps the old buffer for h78_drain(). */
		if (len > H78_RX_STAGING_MAX)
			return NULL;
		uint8_t *grown = (uint8_t *)eh_host_port_dma_alloc_aligned(len, HOSTED_MEM_ALIGNMENT);
		if (!grown) {
			h78_s.alloc_fail++;
			ESP_LOGW(TAG, "dma_alloc(%lu) failed; dropping read",
			         (unsigned long)len);
			return NULL;
		}
		if (*buf)
			eh_host_port_dma_free(*buf);
		*buf = grown;
		double_buf.buffer[index].buf_size = len;"""

FIX_DRAIN = """static void sdio_rx_free_buffer(uint8_t * buf)
{
	/* no-op: keep the static buffer allocated. */
}

#if H78_FIX
/* #078: read and drop a pending transfer that no staging buffer may hold.
 * The host's byte count then matches the CP's again, so the next read starts
 * on a frame boundary instead of offering the same oversize length forever.
 * TCP retransmits the dropped frames. Called with SDIO_DRV_LOCK held. */
static int h78_drain(uint32_t len)
{
	buf_info_t *slot = &double_buf.buffer[double_buf.head];
	uint32_t chunk, data_left = len;

	if (!slot->buf) {
		/* Nothing staged yet: one transport-sized buffer is enough to drain. */
		slot->buf = (uint8_t *)eh_host_port_dma_alloc_aligned(MAX_SDIO_BUFFER_SIZE, HOSTED_MEM_ALIGNMENT);
		if (!slot->buf) {
			h78_s.alloc_fail++;
			return -1;
		}
		slot->buf_size = MAX_SDIO_BUFFER_SIZE;
	}
	chunk = (slot->buf_size / ESP_BLOCK_SIZE) * ESP_BLOCK_SIZE;
	while (data_left) {
		uint32_t n = data_left < chunk ? data_left : chunk;
		uint32_t xfer = ((n + ESP_BLOCK_SIZE - 1) / ESP_BLOCK_SIZE) * ESP_BLOCK_SIZE;
		if (eh_host_port_sdio_read_block(sdio_handle, ESP_SLAVE_CMD53_END_ADDR - data_left,
				slot->buf, xfer, ACQUIRE_LOCK)) {
			h78_s.read_fail++;
			return -1;
		}
		data_left -= n;
	}
	sdio_rx_byte_count = (sdio_rx_byte_count + len) % ESP_RX_BYTE_MAX;
	h78_s.discarded++;
	return 0;
}
#endif
"""


def bus(text, fixed):
    text = sub(text, "static uint32_t sdio_rx_byte_count = 0;\n", COUNTERS)
    # RX: offered length, abandoned and failed reads, completed reads, frames.
    text = sub(text, "\t\trxbuff = sdio_rx_get_buffer(len_from_slave);\n",
               "\t\tif (len_from_slave > h78_s.largest)\n\t\t\th78_s.largest = len_from_slave;\n"
               "\t\trxbuff = sdio_rx_get_buffer(len_from_slave);\n")
    skip = '\t\t\tESP_LOGW(TAG, "rx_get_buffer(%lu) failed; skipping read",'
    if fixed:
        text = sub(text, skip, "#if H78_FIX\n\t\t\tif (h78_drain(len_from_slave) == 0) {\n\t\t\t\tSDIO_DRV_UNLOCK();\n"
                   "\t\t\t\tcontinue;\n\t\t\t}\n#endif\n\t\t\th78_skip(len_from_slave);\n" + skip)
    else:
        text = sub(text, skip, "\t\t\th78_skip(len_from_slave);\n" + skip)
    text = sub(text, '\t\t\t\tESP_LOGE(TAG, "%s: Failed to read data - %d %ld %ld",',
               '\t\t\t\th78_s.read_fail++;\n\t\t\t\tESP_LOGE(TAG, "%s: Failed to read data - %d %ld %ld",')
    text = sub(text, "#if EH_HOST_PORT_SDIO_RX_STAGING_SLOTS == 1\n\t\t/* Publish the only slot.",
               "\t\th78_s.rx_reads++;\n#if EH_HOST_PORT_SDIO_RX_STAGING_SLOTS == 1\n\t\t/* Publish the only slot.")
    text = sub(text, "static esp_err_t sdio_streaming_push_data_to_queue(uint8_t * buf, uint32_t buf_len)\n{\n",
               "static esp_err_t sdio_streaming_push_data_to_queue(uint8_t * buf, uint32_t buf_len)\n{\n"
               "\tuint32_t h78_frames = 0;\n")
    text = sub(text, '\t\tif (sdio_push_pkt_to_queue(pkt_rxbuff, len, offset)) {\n',
               '\t\th78_s.rx_frames++;\n\t\th78_frames++;\n\t\tif (sdio_push_pkt_to_queue(pkt_rxbuff, len, offset)) {\n')
    text = sub(text, "\t} while (buf_len);\n\n\treturn ESP_OK;\n}\n",
               "\t} while (buf_len);\n\n\tif (h78_frames > 1)\n\t\th78_s.multi++;\n\treturn ESP_OK;\n}\n")
    text = sub(text, "\t\t\tif (sdio_push_pkt_to_queue(pkt_rxbuff, len, offset))\n",
               "\t\t\th78_s.rx_frames++;\n\t\t\tif (sdio_push_pkt_to_queue(pkt_rxbuff, len, offset))\n")
    text = sub(text, "out_ok:\n", "out_ok:\n\tif (subframes > 1)\n\t\th78_s.multi++;\n")
    # Staging allocation.
    if fixed:
        text = sub(text, FIX_GET_BUFFER_OLD, FIX_GET_BUFFER_NEW)
        text = sub(text, "static void sdio_rx_free_buffer(uint8_t * buf)\n{\n\t/* no-op: keep the static buffer allocated. */\n}\n",
                   FIX_DRAIN)
    else:
        text = sub(text, '\t\tif (!*buf) {\n\t\t\tESP_LOGW(TAG, "dma_alloc(%lu) failed; dropping read",',
                   '\t\tif (!*buf) {\n\t\t\th78_s.alloc_fail++;\n\t\t\tESP_LOGW(TAG, "dma_alloc(%lu) failed; dropping read",')
    # TX: per-frame path and SW_AGGR path.
    text = sub(text, '\t\t\tESP_LOGV(TAG, "no SDIO write buffers on slave device");',
               '\t\t\th78_s.tx_nocredit++;\n\t\t\tESP_LOGV(TAG, "no SDIO write buffers on slave device");')
    text = sub(text, '\t\t\t\tESP_LOGE(TAG, "%s: %d: Failed to send data: %d %ld %ld", __func__,',
               '\t\t\t\th78_s.tx_fail++;\n\t\t\t\tESP_LOGE(TAG, "%s: %d: Failed to send data: %d %ld %ld", __func__,')
    text = sub(text, "\t\tsdio_tx_buf_count += buf_needed;\n\t\tsdio_tx_buf_count = sdio_tx_buf_count % ESP_TX_BUFFER_MAX;\n",
               "\t\tsdio_tx_buf_count += buf_needed;\n\t\tsdio_tx_buf_count = sdio_tx_buf_count % ESP_TX_BUFFER_MAX;\n"
               "\t\th78_s.tx_ok++;\n\t\tif (h78_skipped_once)\n\t\t\th78_s.tx_after_skip++;\n")
    text = sub(text, "\t\t\tsdio_tx_buf_count += buf_needed;\n\t\t\tsdio_tx_buf_count = sdio_tx_buf_count % ESP_TX_BUFFER_MAX;\n",
               "\t\t\tsdio_tx_buf_count += buf_needed;\n\t\t\tsdio_tx_buf_count = sdio_tx_buf_count % ESP_TX_BUFFER_MAX;\n"
               "\t\t\th78_s.tx_ok++;\n\t\t\tif (h78_skipped_once)\n\t\t\t\th78_s.tx_after_skip++;\n")
    text = sub(text, "\t\t\tsdio_aggr_credit_timeouts++;\n", "\t\t\tsdio_aggr_credit_timeouts++;\n\t\t\th78_s.tx_nocredit++;\n")
    if fixed:
        if "aggr: unrecoverable write failure" not in text:
            raise ValueError("unexpected aggregate write path")
    head = "/* #078 generated: %s variant. */\n#define H78_FIX %d\n#define H78_RX_STAGING_MAX %du\n" % (
        "fix" if fixed else "count", int(fixed), STAGING_MAX)
    return head + text


# ------------------------------------------------------------------ INIT event

INIT_RECORD = """#define TAG "eh_init_evt"

/* #078: what the INIT event told the host about the SDIO receive contract. */
#include "h78.h"
static struct h78_init h78_i;
void h78_init_info(struct h78_init *out)
{
    *out = h78_i;
}
"""


def init_event(text, fixed):
    text = sub(text, '#define TAG "eh_init_evt"\n', INIT_RECORD)
    old = "        eh_host_bus_sdio_set_rx_staging_target(target_size);\n"
    fix = ("#if H78_FIX && EH_HOST_PORT_SDIO_HOST_RX_MODE == EH_HOST_PORT_SDIO_HOST_STREAMING_MODE\n"
           "        /* #078: a CP that omits the SDIO mode TLV may still queue several\n"
           "         * frames for one read. Keep the staging slots dynamic; the bus\n"
           "         * bounds their growth and drains what no slot may hold. */\n"
           "        if (!saw_sdio_mode_tlv && !eh_host_mcu_transport_sdio_sw_aggr_negotiated())\n"
           "            target_size = 0;\n"
           "#endif\n")
    record = ("        h78_i.tlv_seen = saw_sdio_mode_tlv ? 1 : 0;\n"
              "        h78_i.cp_mode = s_slave_sdio_streaming_mode;\n"
              "        h78_i.tx_q = slave_tx_q_size;\n"
              "        h78_i.sw_aggr = eh_host_mcu_transport_sdio_sw_aggr_negotiated() ? 1 : 0;\n"
              "        h78_i.target = target_size;\n"
              "        h78_i.fixed = H78_FIX;\n")
    text = sub(text, old, fix + record + old)
    head = "/* #078 generated: %s variant. */\n#define H78_FIX %d\n" % ("fix" if fixed else "count", int(fixed))
    return head + text


# ------------------------------------------------------------------ assembly

def apply_patch(files, patch):
    """Apply an upstream patch to LF copies in a scratch tree; return the results."""
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", str(patch)],
                       cwd=root, env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(root.parent)), check=True)
        return {rel: (root / rel).read_bytes() for rel in files}


def rpc_sources(hosted):
    """The #070 corrected RPC files, built exactly as rxdiag/rpc_prepare.py does."""
    pins = json.loads((RXDIAG / "rpc-pins.json").read_bytes())
    files = {}
    for name, digest in pins["input"].items():
        group = "host/eh_host_core" if name == "eh_host_core.c" else "host/features/eh_host_feat_rpc"
        raw = (hosted / group / "src" / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("unmatched Hosted RPC source " + name)
        files[name] = lf(raw)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name, data in files.items():
            (root / name).write_bytes(data)
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "--unidiff-zero",
                        "--whitespace=nowarn", str(RXDIAG / "hosted-lifetime.patch")], cwd=root,
                       env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(root.parent)), check=True)
        out = {name: (root / name).read_bytes() for name in files}
    for name, digest in pins["output"].items():
        if sha256(out[name]).hexdigest() != digest:
            raise ValueError("unmatched corrected RPC source " + name)
    return out


def variant(hosted, fixed):
    """Generated sources of one variant: {file name: bytes}."""
    sdio = "host/mcu/eh_host_mcu_transport/src/eh_host_bus_sdio.c"
    init = "host/mcu/eh_host_mcu_transport/src/eh_host_mcu_transport_init_event.c"
    port = "port/os/idf/src/eh_host_port_sdio.c"
    files = {rel: read_pinned(hosted, rel) for rel in (sdio, init, port)}
    if fixed:
        files = apply_patch(files, CRC_PATCH)
    out = {
        "eh_host_bus_sdio.c": bus(files[sdio].decode("utf-8"), fixed).encode("utf-8"),
        "eh_host_mcu_transport_init_event.c": init_event(files[init].decode("utf-8"), fixed).encode("utf-8"),
    }
    if fixed:
        out["eh_host_port_sdio.c"] = files[port]
        out.update(rpc_sources(hosted))
    return out


OVERLAY = """# #078 Hosted SDIO variants. Selected only with -DH78_VARIANT=count|fix.
if(DEFINED H78_VARIANT)
    if(NOT H78_VARIANT MATCHES "^(count|fix)$")
        message(FATAL_ERROR "H78_VARIANT must be count or fix")
    endif()
    set(h78 "${CMAKE_CURRENT_SOURCE_DIR}/main/h78")
    set(h78v "${h78}/${H78_VARIANT}")
    function(h78_replace target filename)
        get_target_property(src ${target} SOURCES)
        set(orig "${src}")
        list(FILTER orig INCLUDE REGEX "(^|/)${filename}$")
        list(LENGTH orig count)
        if(NOT count EQUAL 1)
            message(FATAL_ERROR "Expected one ${filename} in ${target}")
        endif()
        list(REMOVE_ITEM src "${orig}")
        set_property(TARGET ${target} PROPERTY SOURCES "${src}")
        target_sources(${target} PRIVATE "${h78v}/${filename}")
        get_target_property(base ${target} SOURCE_DIR)
        get_filename_component(dir "${orig}" DIRECTORY)
        get_filename_component(dir "${dir}" ABSOLUTE BASE_DIR "${base}")
        target_include_directories(${target} PRIVATE "${dir}" "${h78}")
    endfunction()
    h78_replace(eh_host_mcu_transport eh_host_bus_sdio.c)
    h78_replace(eh_host_mcu_transport eh_host_mcu_transport_init_event.c)
    if(H78_VARIANT STREQUAL "fix")
        h78_replace(eh_host_port_idf eh_host_port_sdio.c)
        h78_replace(eh_host_core eh_host_core.c)
        foreach(unit eh_host_feat_rpc eh_host_feat_rpc_rx eh_host_feat_rpc_tx eh_host_feat_rpc_uid eh_host_feat_rpc_evt)
            h78_replace(eh_host_feat_rpc "${unit}.c")
        endforeach()
    endif()
    idf_component_get_property(h78main main COMPONENT_LIB)
    target_sources(${h78main} PRIVATE "${h78}/h78_emit.c")
    target_include_directories(${h78main} PRIVATE "${h78}")
endif()
"""


def network(text):
    text = sub(text, "extern int network_retire(struct retirement **, uint32_t);\n",
               "extern int network_retire(struct retirement **, uint32_t);\nextern void h78_emit(unsigned);\n")
    text = sub(text, '    lab_event("cp_ext_caps", eh_host_mcu_transport_get_ext_capabilities());\n',
               '    lab_event("cp_ext_caps", eh_host_mcu_transport_get_ext_capabilities());\n    h78_emit(0);\n')
    text = sub(text, "    rc = network_diagnostic(input + 102, ms, input[168], &retirement);\n",
               "    rc = network_diagnostic(input + 102, ms, input[168], &retirement);\n    h78_emit(1);\n")
    text = sub(text, "        rc = network_diagnostic(input + 102, ms + (esp_timer_get_time() - start) / 1000, 0, &retirement);\n",
               "        rc = network_diagnostic(input + 102, ms + (esp_timer_get_time() - start) / 1000, 0, &retirement);\n"
               "        h78_emit(2);\n")
    text = sub(text, "cleanup:\n    physical = await_retirement(&retirement);\n    if (physical) rc = physical;\n",
               "cleanup:\n    physical = await_retirement(&retirement);\n    if (physical) rc = physical;\n    h78_emit(3);\n")
    text = sub(text, "    if (rc == 60) (void)await_retirement(&retirement);\n",
               "    if (rc == 60) (void)await_retirement(&retirement);\n    h78_emit(3);\n")
    return text


def install(source_lab, lab):
    """Copy the image project and Rust archives of the #055 channel lab or the
    #060 held/linger lab into a new lab and install both variants. The source
    lab is only read."""
    source_lab, lab = source_lab.resolve(strict=True), lab.resolve()
    if lab.exists():
        raise ValueError("the new lab must not exist")
    src = source_lab / "p4-image"
    accepted = SOURCE_LABS.get(sha256((src / "main/network.c").read_bytes()).hexdigest())
    if accepted is None:
        raise ValueError("unexpected source network.c")
    cmake_sha, members = accepted
    if sha256((src / "CMakeLists.txt").read_bytes()).hexdigest() != cmake_sha:
        raise ValueError("unexpected source project CMakeLists.txt")
    lab.mkdir()
    shutil.copytree(src, lab / "p4-image")
    for name in members:
        shutil.copy2(source_lab / name, lab / name)
    image = lab / "p4-image"
    hosted = image / HOSTED
    h78 = image / "main/h78"
    h78.mkdir()
    for name in ("h78.h", "h78_emit.c"):
        (h78 / name).write_bytes(lf((HERE / name).read_bytes()))
    (h78 / "overlay.cmake").write_bytes(OVERLAY.encode())
    for name, fixed in (("count", False), ("fix", True)):
        (h78 / name).mkdir()
        for file, data in variant(hosted, fixed).items():
            (h78 / name / file).write_bytes(data)
    net = image / "main/network.c"
    net.write_bytes(network(net.read_text(encoding="ascii")).encode("ascii"))
    cmake = image / "CMakeLists.txt"
    cmake.write_bytes(cmake.read_bytes().rstrip() + b"\n" + INCLUDE.encode() + b"\n")
    return {str(p.relative_to(lab)).replace("\\", "/"): sha256(p.read_bytes()).hexdigest()
            for p in sorted(h78.rglob("*")) if p.is_file()} | {
            "p4-image/main/network.c": sha256(net.read_bytes()).hexdigest(),
            "p4-image/CMakeLists.txt": sha256(cmake.read_bytes()).hexdigest()}


# esp_hosted 3.1.0 co-processor image for the ESP32-C6: examples/ota/coprocessor_ota/cp
# at v3.1.0 with esp_hosted 3.1.0 from the component registry (SimpleGo c6/README.md).
C6_IMAGE_SHA = "4207d73e3ac3df32b30e6b31f33b598aa01a52315dc6b54131679096389b0298"
C6_IMAGE_SIZE = 1163040


def updater(lab, c6_image):
    """Lay out the C6 updater project next to the image project of a lab made by
    install(): same managed Hosted component, same partition table and defaults,
    the fix variant of the Hosted overlay, and the checked C6 image."""
    lab = lab.resolve(strict=True)
    data = c6_image.read_bytes()
    if sha256(data).hexdigest() != C6_IMAGE_SHA or len(data) != C6_IMAGE_SIZE:
        raise ValueError("unexpected C6 image")
    image, dest = lab / "p4-image", lab / "updater"
    if dest.exists():
        raise ValueError("updater project exists")
    shutil.copytree(HERE / "updater", dest)
    for name in ("partitions.csv", "sdkconfig.defaults", "dependencies.lock"):
        shutil.copy2(image / name, dest / name)
    shutil.copytree(image / "managed_components", dest / "managed_components")
    shutil.copytree(image / "main/h78", dest / "main/h78")
    (dest / "c6_image.bin").write_bytes(data)
    return {str(p.relative_to(lab)).replace("\\", "/"): sha256(p.read_bytes()).hexdigest()
            for p in sorted(dest.rglob("*")) if p.is_file() and "managed_components" not in p.parts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_lab", type=Path, help="the #055 channel or #060 stress lab (read only), or the #078 lab with --updater")
    parser.add_argument("lab", type=Path, help="new lab directory, or the C6 image with --updater")
    parser.add_argument("--updater", action="store_true", help="add the C6 updater project to an existing #078 lab")
    args = parser.parse_args()
    if args.updater:
        print(json.dumps(updater(args.source_lab, args.lab), indent=1))
    else:
        print(json.dumps(install(args.source_lab, args.lab), indent=1))
