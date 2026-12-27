/* Detached threads that end: musl's __unmapself frees the stack it runs on. */
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <unistd.h>
static atomic_int done;
static void *run(void *a) { atomic_fetch_add(&done, 1); return a; }
int main(void) {
	pthread_attr_t at; pthread_attr_init(&at); pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
	for (int i = 0; i < 50; i++) { pthread_t t; if (pthread_create(&t, &at, run, 0)) return 2; }
	for (int i = 0; i < 2000 && done < 50; i++) usleep(1000);
	usleep(50000); printf("done %d\n", done); return done == 50 ? 0 : 1;
}
