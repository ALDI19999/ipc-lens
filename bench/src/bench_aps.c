/* bench_aps.c — bench class D workload generator.
 *
 * Produces a bursty CPU load pattern (150 ms burn / 150 ms sleep,
 * 20 bursts). The capture of this workload is the evidence base for
 * the APS evaluation (design §4.3, as implemented in
 * src/detect.py:evaluate_aps): the detector censuses the whole APS
 * event family (_NTO_TRACE_SYS_APS_*) in the capture's SYSTEM
 * class. On this SDP 8.0 target the census is all-zero — the SDP
 * ships no APS programming interface or utility (no sched_aps.h,
 * no aps utility), so the guest cannot run partitions and the
 * measured verdict for class D is "not_present" (a census result,
 * asserted by the bench gate), NOT an unevaluated skip and NOT an
 * anomaly claim.
 *
 * Ground truth label for class D: "workload generated and
 * captured; APS census all-zero; detectors silent". If a future
 * APS-capable target emits APS_BNKR events for this workload, the
 * detector reports them as findings and this gate must be
 * re-labelled — loudly, not silently.
 */
#include "bench_common.h"

int main(void) {
    set_my_priority(10);
    printf("BENCH_APS pid=%d: 20 bursts of 150ms burn / 150ms sleep\n",
           getpid());
    fflush(stdout);
    for (int i = 0; i < 20; i++) {
        burn_ms(150);
        sleep_ms(150);
        printf("BENCH_APS burst %d done\n", i + 1);
        fflush(stdout);
    }
    printf("BENCH_APS_DONE\n");
    fflush(stdout);
    for (;;)
        sleep_ms(1000);
    return 0;
}
