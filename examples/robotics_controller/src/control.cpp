#include <sys/neutrino.h>
int next(int channel) {
    int rcvid = MsgReceive(channel, nullptr, 0, nullptr);
    return rcvid;
}
