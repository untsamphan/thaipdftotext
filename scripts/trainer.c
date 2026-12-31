#include <math.h>
#include <stdlib.h>
#include <string.h>

static unsigned int xorshift32(unsigned int *state) {
    unsigned int x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

static double rand_uniform(unsigned int *state) {
    return (double)(xorshift32(state) & 0xFFFFFFu) / (double)0x1000000u;
}

static double rand_normal(unsigned int *state) {
    double u1 = rand_uniform(state) + 1e-12;
    double u2 = rand_uniform(state);
    return sqrt(-2.0 * log(u1)) * cos(6.283185307179586 * u2);
}

/* Multinomial Logistic Regression with AdamW + cosine LR schedule. */
void train_logreg_c(
    const double *X,      /* N x D */
    const int *y,         /* N */
    int N, int D, int C,
    double *W,            /* C x D */
    double *b,            /* C */
    int epochs,
    int batch_size,
    double lr,
    double wd,
    unsigned int seed,
    double *loss_out      /* epochs */
) {
    int CD = C * D;
    memset(W, 0, (size_t)CD * sizeof(double));
    memset(b, 0, (size_t)C * sizeof(double));

    double *mW = (double *)calloc((size_t)CD, sizeof(double));
    double *vW = (double *)calloc((size_t)CD, sizeof(double));
    double *mb = (double *)calloc((size_t)C, sizeof(double));
    double *vb = (double *)calloc((size_t)C, sizeof(double));
    double *gW = (double *)malloc((size_t)CD * sizeof(double));
    double *gb = (double *)malloc((size_t)C * sizeof(double));
    double *logits = (double *)malloc((size_t)C * sizeof(double));
    int *perm = (int *)malloc((size_t)N * sizeof(int));
    for (int i = 0; i < N; i++) perm[i] = i;

    const double beta1 = 0.9, beta2 = 0.999, eps = 1e-8;
    double b1t = 1.0, b2t = 1.0;

    for (int ep = 0; ep < epochs; ep++) {
        for (int i = N - 1; i > 0; i--) {
            int j = (int)(xorshift32(&seed) % (unsigned int)(i + 1));
            int tmp = perm[i]; perm[i] = perm[j]; perm[j] = tmp;
        }
        double cur_lr = lr * 0.5 * (1.0 + cos(3.141592653589793 * (double)ep / (double)epochs));
        double ep_loss = 0.0;

        for (int st = 0; st < N; st += batch_size) {
            int en = st + batch_size;
            if (en > N) en = N;
            int bs = en - st;
            double inv_bs = 1.0 / (double)bs;

            memset(gW, 0, (size_t)CD * sizeof(double));
            memset(gb, 0, (size_t)C * sizeof(double));

            for (int bi = st; bi < en; bi++) {
                int idx = perm[bi];
                const double *xi = X + (size_t)idx * D;
                int yi = y[idx];
                double max_l = -1e300;
                for (int c = 0; c < C; c++) {
                    const double *wc = W + (size_t)c * D;
                    double s = b[c];
                    for (int j = 0; j < D; j++) s += wc[j] * xi[j];
                    logits[c] = s;
                    if (s > max_l) max_l = s;
                }
                double sum_e = 0.0;
                for (int c = 0; c < C; c++) {
                    logits[c] = exp(logits[c] - max_l);
                    sum_e += logits[c];
                }
                double inv_s = 1.0 / sum_e;
                double py = logits[yi] * inv_s;
                ep_loss -= log(py > 1e-15 ? py : 1e-15);

                for (int c = 0; c < C; c++) {
                    double err = logits[c] * inv_s - (c == yi ? 1.0 : 0.0);
                    gb[c] += err;
                    double *gwc = gW + (size_t)c * D;
                    for (int j = 0; j < D; j++) gwc[j] += err * xi[j];
                }
            }

            b1t *= beta1;
            b2t *= beta2;
            double bc1 = 1.0 / (1.0 - b1t);
            double bc2 = 1.0 / (1.0 - b2t);
            double decay = 1.0 - cur_lr * wd;

            for (int k = 0; k < CD; k++) {
                double g = gW[k] * inv_bs;
                mW[k] = beta1 * mW[k] + (1.0 - beta1) * g;
                vW[k] = beta2 * vW[k] + (1.0 - beta2) * g * g;
                W[k] = W[k] * decay - cur_lr * (mW[k] * bc1) / (sqrt(vW[k] * bc2) + eps);
            }
            for (int c = 0; c < C; c++) {
                double g = gb[c] * inv_bs;
                mb[c] = beta1 * mb[c] + (1.0 - beta1) * g;
                vb[c] = beta2 * vb[c] + (1.0 - beta2) * g * g;
                b[c] -= cur_lr * (mb[c] * bc1) / (sqrt(vb[c] * bc2) + eps);
            }
        }
        if (loss_out) loss_out[ep] = ep_loss / (double)N;
    }

    free(mW); free(vW); free(mb); free(vb);
    free(gW); free(gb); free(logits); free(perm);
}

/* 2-layer MLP (D -> H -> C) with He init, ReLU, Dropout, AdamW, grad clipping, cosine LR. */
void train_mlp_c(
    const double *X,      /* N x D (standardized) */
    const int *y,         /* N */
    int N, int D, int H, int C,
    double *W1,           /* H x D */
    double *b1,           /* H */
    double *W2,           /* C x H */
    double *b2,           /* C */
    int epochs,
    int batch_size,
    double lr,
    double wd,
    double dropout,
    double input_noise,
    unsigned int seed,
    double *loss_out      /* epochs */
) {
    int HD = H * D;
    int CH = C * H;
    double scale1 = sqrt(2.0 / (double)D);
    double scale2 = sqrt(2.0 / (double)H);
    for (int i = 0; i < HD; i++) W1[i] = rand_normal(&seed) * scale1;
    memset(b1, 0, (size_t)H * sizeof(double));
    for (int i = 0; i < CH; i++) W2[i] = rand_normal(&seed) * scale2;
    memset(b2, 0, (size_t)C * sizeof(double));

    double *mW1 = (double *)calloc((size_t)HD, sizeof(double));
    double *vW1 = (double *)calloc((size_t)HD, sizeof(double));
    double *mb1 = (double *)calloc((size_t)H, sizeof(double));
    double *vb1 = (double *)calloc((size_t)H, sizeof(double));
    double *mW2 = (double *)calloc((size_t)CH, sizeof(double));
    double *vW2 = (double *)calloc((size_t)CH, sizeof(double));
    double *mb2 = (double *)calloc((size_t)C, sizeof(double));
    double *vb2 = (double *)calloc((size_t)C, sizeof(double));

    double *gW1 = (double *)malloc((size_t)HD * sizeof(double));
    double *gb1 = (double *)malloc((size_t)H * sizeof(double));
    double *gW2 = (double *)malloc((size_t)CH * sizeof(double));
    double *gb2 = (double *)malloc((size_t)C * sizeof(double));

    double *xbuf = (double *)malloc((size_t)D * sizeof(double));
    double *h_act = (double *)malloc((size_t)H * sizeof(double));
    double *h_mask = (double *)malloc((size_t)H * sizeof(double));
    double *dh = (double *)malloc((size_t)H * sizeof(double));
    double *logits = (double *)malloc((size_t)C * sizeof(double));
    int *perm = (int *)malloc((size_t)N * sizeof(int));
    for (int i = 0; i < N; i++) perm[i] = i;

    const double beta1 = 0.9, beta2 = 0.999, eps = 1e-8;
    const double keep_p = 1.0 - dropout;
    const double inv_keep = keep_p > 0.0 ? (1.0 / keep_p) : 1.0;
    double b1t = 1.0, b2t = 1.0;

    for (int ep = 0; ep < epochs; ep++) {
        for (int i = N - 1; i > 0; i--) {
            int j = (int)(xorshift32(&seed) % (unsigned int)(i + 1));
            int tmp = perm[i]; perm[i] = perm[j]; perm[j] = tmp;
        }
        double cur_lr = lr * 0.5 * (1.0 + cos(3.141592653589793 * (double)ep / (double)epochs));
        double ep_loss = 0.0;

        for (int st = 0; st < N; st += batch_size) {
            int en = st + batch_size;
            if (en > N) en = N;
            int bs = en - st;
            double inv_bs = 1.0 / (double)bs;

            memset(gW1, 0, (size_t)HD * sizeof(double));
            memset(gb1, 0, (size_t)H * sizeof(double));
            memset(gW2, 0, (size_t)CH * sizeof(double));
            memset(gb2, 0, (size_t)C * sizeof(double));

            for (int bi = st; bi < en; bi++) {
                int idx = perm[bi];
                const double *xraw = X + (size_t)idx * D;
                const double *xi = xraw;
                if (input_noise > 0.0) {
                    for (int j = 0; j < D; j++) xbuf[j] = xraw[j] + input_noise * rand_normal(&seed);
                    xi = xbuf;
                }
                int yi = y[idx];

                /* Forward layer 1 + ReLU + Dropout */
                for (int h = 0; h < H; h++) {
                    const double *w1h = W1 + (size_t)h * D;
                    double s = b1[h];
                    for (int j = 0; j < D; j++) s += w1h[j] * xi[j];
                    if (s > 0.0) {
                        if (dropout > 0.0 && rand_uniform(&seed) < dropout) {
                            h_act[h] = 0.0;
                            h_mask[h] = 0.0;
                        } else {
                            h_act[h] = s * inv_keep;
                            h_mask[h] = inv_keep;
                        }
                    } else {
                        h_act[h] = 0.0;
                        h_mask[h] = 0.0;
                    }
                }

                /* Forward layer 2 */
                double max_l = -1e300;
                for (int c = 0; c < C; c++) {
                    const double *w2c = W2 + (size_t)c * H;
                    double s = b2[c];
                    for (int h = 0; h < H; h++) s += w2c[h] * h_act[h];
                    logits[c] = s;
                    if (s > max_l) max_l = s;
                }
                double sum_e = 0.0;
                for (int c = 0; c < C; c++) {
                    logits[c] = exp(logits[c] - max_l);
                    sum_e += logits[c];
                }
                double inv_s = 1.0 / sum_e;
                double py = logits[yi] * inv_s;
                ep_loss -= log(py > 1e-15 ? py : 1e-15);

                /* Backward layer 2 + accumulate dh */
                memset(dh, 0, (size_t)H * sizeof(double));
                for (int c = 0; c < C; c++) {
                    double err = logits[c] * inv_s - (c == yi ? 1.0 : 0.0);
                    gb2[c] += err;
                    double *gw2c = gW2 + (size_t)c * H;
                    const double *w2c = W2 + (size_t)c * H;
                    for (int h = 0; h < H; h++) {
                        gw2c[h] += err * h_act[h];
                        dh[h] += err * w2c[h];
                    }
                }

                /* Backward layer 1 */
                for (int h = 0; h < H; h++) {
                    double dpre = dh[h] * h_mask[h];
                    if (dpre == 0.0) continue;
                    gb1[h] += dpre;
                    double *gw1h = gW1 + (size_t)h * D;
                    for (int j = 0; j < D; j++) gw1h[j] += dpre * xi[j];
                }
            }

            /* Global gradient norm clipping (max_norm = 5.0) */
            double gnorm2 = 0.0;
            for (int k = 0; k < HD; k++) { double g = gW1[k] * inv_bs; gnorm2 += g * g; }
            for (int k = 0; k < H; k++)  { double g = gb1[k] * inv_bs; gnorm2 += g * g; }
            for (int k = 0; k < CH; k++) { double g = gW2[k] * inv_bs; gnorm2 += g * g; }
            for (int k = 0; k < C; k++)  { double g = gb2[k] * inv_bs; gnorm2 += g * g; }
            double gscale = inv_bs;
            double gnorm = sqrt(gnorm2);
            if (gnorm > 5.0) gscale *= (5.0 / gnorm);

            b1t *= beta1;
            b2t *= beta2;
            double bc1 = 1.0 / (1.0 - b1t);
            double bc2 = 1.0 / (1.0 - b2t);
            double decay = 1.0 - cur_lr * wd;

            for (int k = 0; k < HD; k++) {
                double g = gW1[k] * gscale;
                mW1[k] = beta1 * mW1[k] + (1.0 - beta1) * g;
                vW1[k] = beta2 * vW1[k] + (1.0 - beta2) * g * g;
                W1[k] = W1[k] * decay - cur_lr * (mW1[k] * bc1) / (sqrt(vW1[k] * bc2) + eps);
            }
            for (int k = 0; k < H; k++) {
                double g = gb1[k] * gscale;
                mb1[k] = beta1 * mb1[k] + (1.0 - beta1) * g;
                vb1[k] = beta2 * vb1[k] + (1.0 - beta2) * g * g;
                b1[k] -= cur_lr * (mb1[k] * bc1) / (sqrt(vb1[k] * bc2) + eps);
            }
            for (int k = 0; k < CH; k++) {
                double g = gW2[k] * gscale;
                mW2[k] = beta1 * mW2[k] + (1.0 - beta1) * g;
                vW2[k] = beta2 * vW2[k] + (1.0 - beta2) * g * g;
                W2[k] = W2[k] * decay - cur_lr * (mW2[k] * bc1) / (sqrt(vW2[k] * bc2) + eps);
            }
            for (int k = 0; k < C; k++) {
                double g = gb2[k] * gscale;
                mb2[k] = beta1 * mb2[k] + (1.0 - beta1) * g;
                vb2[k] = beta2 * vb2[k] + (1.0 - beta2) * g * g;
                b2[k] -= cur_lr * (mb2[k] * bc1) / (sqrt(vb2[k] * bc2) + eps);
            }
        }
        if (loss_out) loss_out[ep] = ep_loss / (double)N;
    }

    free(mW1); free(vW1); free(mb1); free(vb1);
    free(mW2); free(vW2); free(mb2); free(vb2);
    free(gW1); free(gb1); free(gW2); free(gb2);
    free(xbuf); free(h_act); free(h_mask); free(dh); free(logits); free(perm);
}
