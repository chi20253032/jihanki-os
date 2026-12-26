// gcc -Wall -fsanitize=address,undefined test_core.c -o t && ./t
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "servo_core.h"
static int play(servo_job_t *j, int drop_at, int *last_on, int *maxstep) {
    int prev = 0, end = -1; *last_on = -1; *maxstep = 0; j->run = true; j->dropped = j->clear = false; j->drop_ms = -1;
    for (int t = 0; t < 20000 && j->run; t += 5) {
        int v = servo_step(j, j->t0 + t, !(drop_at >= 0 && t >= drop_at && t < drop_at + 60));
        assert(v == 0 || (v >= 900 && v <= 2100));
        if (v) *last_on = t;
        if (prev && v) { int d = v > prev ? v - prev : prev - v; if (d > *maxstep) *maxstep = d; }
        prev = v; end = t;
    }
    assert(!j->run && prev == 0); return end;
}
int main(void) {
    int on, st;
    servo_job_t j = {.n = 0, .from = 1048, .to = 1450, .hold = 600, .ramp = 600, .settle = 400, .tail = 2500, .t0 = 0xfffffe00u};   // 時計が一周しても動く
    int e = play(&j, -1, &on, &st); assert(e == 1600 && on == 1595 && st <= 6);
    j.watch = true; e = play(&j, 300, &on, &st); assert(j.dropped && j.drop_ms == 300 && e == 1600 && on == 1595);
    e = play(&j, 3000, &on, &st); assert(j.dropped && e == 3000 && on == 1595);
    e = play(&j, -1, &on, &st); assert(!j.dropped && e == 4100 && on == 1595);
    j.run = true; j.dropped = j.clear = false; for (int t = 0; t < 5000; t += 5) servo_step(&j, j.t0 + t, false); assert(!j.dropped);   // 最初からふさがっているのは「落ちた」にしない
    servo_dead_t d = {true, 5}; assert(!servo_expired(&d, 0xfffffff0u) && servo_expired(&d, 6) && !servo_expired(&d, 7));
    static box_t b; memset(&b, 0xa5, sizeof b); assert(!box_ok(&b)); box_clear(&b, 3); assert(box_ok(&b));
    for (int i = 0; i < 100; i++) box_put(&b, i, "あいうえおかきくけこさしすせそたちつてと", 60);
    assert(box_ok(&b) && b.next == 100 && strlen(b.row[0].s) == 42); b.next ^= 1; assert(!box_ok(&b));
    puts("サーボとブラックボックス: 全部OK"); return 0;
}
