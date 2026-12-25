// 土台（C、USBで入れる）と中継エンジン（.mpy、Wi-Fiで届く）の約束ごと。
// 変えるときは RELAY_ABI を上げる。合わないエンジンは土台が受け付けない。
#ifndef RELAY_API_H
#define RELAY_API_H
#include <stdint.h>
#define RELAY_ABI 0x4a520001u
typedef struct {
    uint32_t ap, sta, mask, dns;        // ネットワーク順
} relay_env_t;
typedef struct {
    uint32_t abi;
    int (*packet)(uint8_t *ip, int have, int from_ap, uint32_t ms, const relay_env_t *env);   // 0=Picoあて 1=捨てる 2=送る
} relay_api_t;
#endif
