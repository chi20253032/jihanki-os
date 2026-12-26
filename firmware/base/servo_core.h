// サーボ1本の動き。割り込みから5msごとに呼ぶ。止まる時刻を先に決めてあるので、OSが固まっても必ず力が抜ける。
// PCでも試せるよう、部品に触る処理は入れない（test_core.c）
#include <stdint.h>
#include <stdbool.h>

typedef struct {
    volatile bool run, dropped;
    bool watch, clear;
    int n, from, to;                    // サーボの番号、開く角度と真ん中（マイクロ秒）
    int32_t hold, ramp, settle, tail;   // 開いておく、ゆっくり戻す、落ち着く、落ちるのを待つ（ミリ秒）
    uint32_t t0;
    volatile int32_t drop_ms;
} servo_job_t;

typedef struct { bool armed; uint32_t until; } servo_dead_t;

// 今の時刻に出すべき信号（0は力を抜く、-1は変えない）
static inline int servo_step(servo_job_t *j, uint32_t now, bool sensor_high) {
    int32_t e = (int32_t)(now - j->t0);
    if (j->watch && !j->dropped) {
        if (sensor_high) j->clear = true;
        else if (j->clear) { j->dropped = true; j->drop_ms = e; }   // 何もない状態から、ふさがったときだけ
    }
    if (e < j->hold) return j->from;
    e -= j->hold;
    if (e < j->ramp) return j->from + (int)((int64_t)(j->to - j->from) * e / j->ramp);
    e -= j->ramp;
    if (e < j->settle) return j->to;
    e -= j->settle;
    if (!j->watch || j->dropped || e >= j->tail) j->run = false;
    return 0;
}

static inline bool servo_expired(servo_dead_t *d, uint32_t now) {
    if (!d->armed || (int32_t)(now - d->until) < 0) return false;
    d->armed = false;
    return true;
}

// ---- ブラックボックス。電源が入っている間は、再起動しても消えないメモリに置く ----
#define BOX_N 24
#define BOX_W 44
#define BOX_MAGIC 0x4a424f58u
typedef struct { uint32_t ms; char s[BOX_W]; } box_row_t;
typedef struct { uint32_t magic, next, at, boots, sum; box_row_t row[BOX_N]; } box_t;

static inline uint32_t box_sum(const box_t *b) { return b->magic ^ (b->next * 2654435761u) ^ (b->boots * 40503u) ^ 0x5a5a1234u; }
static inline bool box_ok(const box_t *b) { return b->magic == BOX_MAGIC && b->sum == box_sum(b); }
static inline void box_clear(box_t *b, uint32_t boots) {
    b->magic = BOX_MAGIC; b->next = 0; b->at = 0; b->boots = boots;
    for (int i = 0; i < BOX_N; i++) { b->row[i].ms = 0; b->row[i].s[0] = 0; }
    b->sum = box_sum(b);
}
static inline void box_put(box_t *b, uint32_t ms, const char *s, size_t n) {
    box_row_t *r = &b->row[b->next % BOX_N];
    if (n > BOX_W - 1) { n = BOX_W - 1; while (n && ((unsigned char)s[n] & 0xC0) == 0x80) n--; }  // 日本語の途中で切らない
    r->ms = ms;
    for (size_t i = 0; i < n; i++) r->s[i] = s[i];
    r->s[n] = 0;
    b->next++;
    b->sum = box_sum(b);
}
