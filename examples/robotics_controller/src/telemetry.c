#include <syslog.h>
void report(int value) {
    char buf[32];
    itoa(value, buf, 10);
    syslog(LOG_INFO, "%s", buf);
}
