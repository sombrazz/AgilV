#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <lgpio.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <time.h>

#define MAX_SLOTS 64
#define ROOM_COMPAT 8
#define LG_BAD_PWM_MICROS_CODE -86
#define LG_BAD_SERVO_FREQ_CODE -100
#define LG_BAD_SERVO_WIDTH_CODE -101
#define LG_BAD_PWM_FREQ_CODE -102
#define LG_BAD_PWM_DUTY_CODE -103

enum {
    FASE_ESPERA_OFFSET = 0,
    FASE_ALTO = 1,
    FASE_BAIXO = 2,
};

typedef struct {
    int ativo;
    int handle;
    int gpio;
    int fase;
    uint64_t on_ns;
    uint64_t off_ns;
    uint64_t prox_ns;
    int ciclos_restantes; /* -1 = infinito */
    int pend_valido;
    uint64_t pend_on_ns;
    uint64_t pend_off_ns;
    int pend_ciclos;
} PinoSlot;

static pthread_mutex_t g_life_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_cv;
static int g_cv_init = 0;
static int g_iniciado = 0;
static int g_parar = 0;
static pthread_t g_thread;
static PinoSlot g_slots[MAX_SLOTS];

static uint64_t agora_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static void ns_para_timespec(uint64_t ns, struct timespec *ts) {
    ts->tv_sec = (time_t)(ns / 1000000000ULL);
    ts->tv_nsec = (long)(ns % 1000000000ULL);
}

static PinoSlot *buscar_slot_ativo(int handle, int gpio) {
    for (int i = 0; i < MAX_SLOTS; i++) {
        if (g_slots[i].ativo && g_slots[i].handle == handle && g_slots[i].gpio == gpio) {
            return &g_slots[i];
        }
    }
    return NULL;
}

static PinoSlot *buscar_slot_livre(void) {
    for (int i = 0; i < MAX_SLOTS; i++) {
        if (!g_slots[i].ativo) {
            return &g_slots[i];
        }
    }
    return NULL;
}

static void promover_pendente(PinoSlot *s, uint64_t agora) {
    s->on_ns = s->pend_on_ns;
    s->off_ns = s->pend_off_ns;
    s->ciclos_restantes = s->pend_ciclos;
    s->pend_valido = 0;
    if (s->on_ns == 0 && s->off_ns == 0) {
        lgGpioWrite(s->handle, s->gpio, 0);
        s->ativo = 0;
        return;
    }
    if (s->on_ns > 0) {
        lgGpioWrite(s->handle, s->gpio, 1);
        s->fase = FASE_ALTO;
        s->prox_ns = agora + s->on_ns;
    } else {
        lgGpioWrite(s->handle, s->gpio, 0);
        s->fase = FASE_BAIXO;
        s->prox_ns = agora + s->off_ns;
    }
}

static uint64_t avancar_borda(uint64_t prevista_ns, uint64_t duracao_ns, uint64_t agora) {
    uint64_t prox = prevista_ns + duracao_ns;
    if (prox <= agora) {
        prox = agora + duracao_ns;
    }
    return prox;
}

static void processar_slot(PinoSlot *s, uint64_t agora) {
    if (!s->ativo || s->prox_ns > agora) {
        return;
    }
    if (s->fase == FASE_ESPERA_OFFSET) {
        if (s->on_ns > 0) {
            lgGpioWrite(s->handle, s->gpio, 1);
            s->fase = FASE_ALTO;
            s->prox_ns = avancar_borda(s->prox_ns, s->on_ns, agora);
        } else {
            lgGpioWrite(s->handle, s->gpio, 0);
            s->fase = FASE_BAIXO;
            s->prox_ns = avancar_borda(s->prox_ns, s->off_ns, agora);
        }
        return;
    }
    if (s->fase == FASE_ALTO) {
        if (s->ciclos_restantes > 0) {
            s->ciclos_restantes--;
        }
        if (s->off_ns > 0) {
            lgGpioWrite(s->handle, s->gpio, 0);
            s->fase = FASE_BAIXO;
            s->prox_ns = avancar_borda(s->prox_ns, s->off_ns, agora);
            return;
        }
        if (s->pend_valido) {
            promover_pendente(s, agora);
            return;
        }
        if (s->ciclos_restantes == 0) {
            lgGpioWrite(s->handle, s->gpio, 0);
            s->ativo = 0;
            return;
        }
        s->prox_ns = avancar_borda(s->prox_ns, s->on_ns, agora);
        return;
    }
    /* FASE_BAIXO */
    if (s->pend_valido) {
        promover_pendente(s, agora);
        return;
    }
    if (s->ciclos_restantes == 0) {
        lgGpioWrite(s->handle, s->gpio, 0);
        s->ativo = 0;
        return;
    }
    if (s->on_ns > 0) {
        lgGpioWrite(s->handle, s->gpio, 1);
        s->fase = FASE_ALTO;
        s->prox_ns = avancar_borda(s->prox_ns, s->on_ns, agora);
    } else {
        s->prox_ns = avancar_borda(s->prox_ns, s->off_ns, agora);
    }
}

static void *worker_pulsos(void *arg) {
    (void)arg;
    pthread_mutex_lock(&g_mu);
    while (!g_parar) {
        uint64_t agora = agora_ns();
        uint64_t menor_prox = 0;
        int algum_ativo = 0;
        for (int i = 0; i < MAX_SLOTS; i++) {
            PinoSlot *s = &g_slots[i];
            if (!s->ativo) {
                continue;
            }
            processar_slot(s, agora);
            if (s->ativo) {
                if (!algum_ativo || s->prox_ns < menor_prox) {
                    menor_prox = s->prox_ns;
                    algum_ativo = 1;
                }
            }
        }
        if (g_parar) {
            break;
        }
        if (!algum_ativo) {
            pthread_cond_wait(&g_cv, &g_mu);
        } else {
            agora = agora_ns();
            if (menor_prox <= agora) {
                continue;
            }
            struct timespec alvo;
            ns_para_timespec(menor_prox, &alvo);
            int rc = pthread_cond_timedwait(&g_cv, &g_mu, &alvo);
            if (rc != 0 && rc != ETIMEDOUT) {
                struct timespec pausa = {0, 200000L};
                pthread_mutex_unlock(&g_mu);
                nanosleep(&pausa, NULL);
                pthread_mutex_lock(&g_mu);
            }
        }
    }
    pthread_mutex_unlock(&g_mu);
    return NULL;
}

static int iniciar_interno(void) {
    if (g_iniciado) {
        return 0;
    }
    memset(g_slots, 0, sizeof(g_slots));
    if (!g_cv_init) {
        pthread_condattr_t attr;
        if (pthread_condattr_init(&attr) != 0) {
            return -1;
        }
        pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
        int rc = pthread_cond_init(&g_cv, &attr);
        pthread_condattr_destroy(&attr);
        if (rc != 0) {
            return -1;
        }
        g_cv_init = 1;
    }
    g_parar = 0;
    if (pthread_create(&g_thread, NULL, worker_pulsos, NULL) != 0) {
        return -1;
    }
    g_iniciado = 1;
    return 0;
}

int agv_pulsos_iniciar(void) {
    pthread_mutex_lock(&g_life_mu);
    int rc = iniciar_interno();
    pthread_mutex_unlock(&g_life_mu);
    return rc;
}

void agv_pulsos_encerrar(void) {
    pthread_mutex_lock(&g_life_mu);
    if (!g_iniciado) {
        pthread_mutex_unlock(&g_life_mu);
        return;
    }
    pthread_mutex_lock(&g_mu);
    g_parar = 1;
    for (int i = 0; i < MAX_SLOTS; i++) {
        if (g_slots[i].ativo) {
            lgGpioWrite(g_slots[i].handle, g_slots[i].gpio, 0);
            g_slots[i].ativo = 0;
            g_slots[i].pend_valido = 0;
        }
    }
    pthread_cond_broadcast(&g_cv);
    pthread_mutex_unlock(&g_mu);
    pthread_join(g_thread, NULL);
    g_iniciado = 0;
    g_parar = 0;
    pthread_mutex_unlock(&g_life_mu);
}

int agv_tx_pulse(
    int handle,
    int gpio,
    int pulse_on_us,
    int pulse_off_us,
    int pulse_offset_us,
    int pulse_cycles
) {
    if (pulse_on_us < 0 || pulse_off_us < 0 || pulse_offset_us < 0 || pulse_cycles < 0) {
        return LG_BAD_PWM_MICROS_CODE;
    }
    if (agv_pulsos_iniciar() != 0) {
        return -1;
    }
    pthread_mutex_lock(&g_mu);
    PinoSlot *s = buscar_slot_ativo(handle, gpio);
    if (pulse_on_us == 0 && pulse_off_us == 0) {
        if (s != NULL) {
            s->ativo = 0;
            s->pend_valido = 0;
        }
        int wr = lgGpioWrite(handle, gpio, 0);
        pthread_cond_signal(&g_cv);
        pthread_mutex_unlock(&g_mu);
        return wr < 0 ? wr : 0;
    }

    uint64_t on_ns = (uint64_t)pulse_on_us * 1000ULL;
    uint64_t off_ns = (uint64_t)pulse_off_us * 1000ULL;
    int ciclos = pulse_cycles > 0 ? pulse_cycles : -1;

    if (s != NULL) {
        s->pend_valido = 1;
        s->pend_on_ns = on_ns;
        s->pend_off_ns = off_ns;
        s->pend_ciclos = ciclos;
        pthread_cond_signal(&g_cv);
        pthread_mutex_unlock(&g_mu);
        return ROOM_COMPAT;
    }

    s = buscar_slot_livre();
    if (s == NULL) {
        pthread_mutex_unlock(&g_mu);
        return -1;
    }
    uint64_t agora = agora_ns();
    memset(s, 0, sizeof(*s));
    s->ativo = 1;
    s->handle = handle;
    s->gpio = gpio;
    s->on_ns = on_ns;
    s->off_ns = off_ns;
    s->ciclos_restantes = ciclos;
    if (pulse_offset_us > 0) {
        lgGpioWrite(handle, gpio, 0);
        s->fase = FASE_ESPERA_OFFSET;
        s->prox_ns = agora + (uint64_t)pulse_offset_us * 1000ULL;
    } else if (on_ns > 0) {
        lgGpioWrite(handle, gpio, 1);
        s->fase = FASE_ALTO;
        s->prox_ns = agora + on_ns;
    } else {
        lgGpioWrite(handle, gpio, 0);
        s->fase = FASE_BAIXO;
        s->prox_ns = agora + off_ns;
    }
    pthread_cond_signal(&g_cv);
    pthread_mutex_unlock(&g_mu);
    return ROOM_COMPAT;
}

int agv_tx_pwm(
    int handle,
    int gpio,
    double freq_hz,
    double duty_pct,
    int offset_us,
    int cycles
) {
    if (freq_hz == 0.0) {
        return agv_tx_pulse(handle, gpio, 0, 0, 0, 0);
    }
    if (freq_hz < 0.1 || freq_hz > 10000.0) {
        return LG_BAD_PWM_FREQ_CODE;
    }
    if (duty_pct < 0.0 || duty_pct > 100.0) {
        return LG_BAD_PWM_DUTY_CODE;
    }
    if (duty_pct == 0.0 && cycles == 0) {
        return agv_tx_pulse(handle, gpio, 0, 0, 0, 0);
    }
    double period_us = 1000000.0 / freq_hz;
    int period_int = (int)(period_us + 0.5);
    int on_us = (int)(duty_pct / 100.0 * period_us + 0.5);
    if (on_us > period_int) {
        on_us = period_int;
    }
    int off_us = period_int - on_us;
    if (off_us < 0) {
        off_us = 0;
    }
    return agv_tx_pulse(handle, gpio, on_us, off_us, offset_us, cycles);
}

int agv_tx_servo(
    int handle,
    int gpio,
    int width_us,
    int freq_hz,
    int offset_us,
    int cycles
) {
    if (width_us == 0) {
        return agv_tx_pulse(handle, gpio, 0, 0, 0, 0);
    }
    if (freq_hz < 40 || freq_hz > 500) {
        return LG_BAD_SERVO_FREQ_CODE;
    }
    if (width_us < 500 || width_us > 2500) {
        return LG_BAD_SERVO_WIDTH_CODE;
    }
    int period_us = (int)(1000000.0 / (double)freq_hz + 0.5);
    int off_us = period_us - width_us;
    if (off_us < 0) {
        return LG_BAD_SERVO_WIDTH_CODE;
    }
    return agv_tx_pulse(handle, gpio, width_us, off_us, offset_us, cycles);
}

int agv_tx_busy(int handle, int gpio) {
    pthread_mutex_lock(&g_mu);
    int ativo = buscar_slot_ativo(handle, gpio) != NULL ? 1 : 0;
    pthread_mutex_unlock(&g_mu);
    return ativo;
}

int agv_tx_room(int handle, int gpio) {
    (void)handle;
    (void)gpio;
    return ROOM_COMPAT;
}
