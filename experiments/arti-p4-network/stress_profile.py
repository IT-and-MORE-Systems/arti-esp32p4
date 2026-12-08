"""Prepare the two isolated stress builds in a fresh #052 prepared workspace."""
import argparse
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent

def configure(lab, idf):
    main = lab / "p4-image/main"
    project = lab / "p4-image/CMakeLists.txt"
    source = idf / "components/lwip/lwip/src/api/api_msg.c"
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "cf1227b80c394c8007102ec2a07c20d50f3ae1069186a6780493bbde636fd426":
        raise ValueError("unmatched pinned lwIP source")
    anchor = b"if (linger_wait_required) {"
    if raw.count(anchor) != 1 or "SG58_PROFILE" in project.read_text():
        raise ValueError("need fresh workspace and exact linger branch")
    (main / "api_msg_linger.c").write_bytes(raw.replace(anchor, anchor +
        b"\n      extern void sg58_linger_pending(unsigned);\n      sg58_linger_pending(tpcb->local_port);"))
    with (main / "CMakeLists.txt").open("a") as out:
        out.write("""
if(SG58_PROFILE MATCHES "^(held|linger)$")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE SG58_STRESS=1)
    if(SG58_PROFILE STREQUAL "linger")
        target_sources(${COMPONENT_LIB} PRIVATE linger_probe.c)
        target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=sys_arch_sem_wait")
    endif()
endif()
""")
    with project.open("a") as out:
        out.write("""
if(SG58_PROFILE STREQUAL "linger")
    idf_component_get_property(lwip_target lwip COMPONENT_LIB)
    get_target_property(src ${lwip_target} SOURCES)
    list(FILTER src EXCLUDE REGEX "/api_msg[.]c$")
    set_property(TARGET ${lwip_target} PROPERTY SOURCES "${src}")
    target_sources(${lwip_target} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/main/api_msg_linger.c")
endif()
""")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("idf", type=Path)
    args = parser.parse_args()
    configure(args.lab, args.idf)
