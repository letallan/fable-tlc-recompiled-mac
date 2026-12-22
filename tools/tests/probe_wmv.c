// Read the actual timestamp bounds for each stream. ASF duration alone does
// not identify the last video packet, even for the three original logos.
#include <libavformat/avformat.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct {
    int64_t first, last, gap;
    unsigned count;
} Bounds;

static int probe(const char *path) {
    AVFormatContext *fmt = NULL;
    AVPacket *packet = av_packet_alloc();
    Bounds *bounds = NULL;
    int status = 1;
    if (!packet || avformat_open_input(&fmt, path, NULL, NULL) < 0 ||
        avformat_find_stream_info(fmt, NULL) < 0 || !fmt->nb_streams)
        goto done;
    unsigned streams = fmt->nb_streams;
    bounds = calloc(streams, sizeof(*bounds));
    if (!bounds)
        goto done;
    int result;
    while ((result = av_read_frame(fmt, packet)) >= 0) {
        if ((unsigned)packet->stream_index >= streams)
            goto done;
        Bounds *b = &bounds[packet->stream_index];
        if (packet->pts != AV_NOPTS_VALUE) {
            if (!b->count || b->first > packet->pts)
                b->first = packet->pts;
            if (b->count && packet->pts - b->last > b->gap)
                b->gap = packet->pts - b->last;
            if (!b->count || b->last < packet->pts)
                b->last = packet->pts;
            b->count++;
        }
        av_packet_unref(packet);
    }
    if (result != AVERROR_EOF)
        goto done;
    for (unsigned i = 0; i < streams; ++i) {
        const AVStream *stream = fmt->streams[i];
        double unit = av_q2d(stream->time_base);
        const char *type = av_get_media_type_string(stream->codecpar->codec_type);
        if (!bounds[i].count)
            goto done;
        printf("%s\t%s\t%u\t%.3f\t%.3f\t%.3f\n", path, type ? type : "other", bounds[i].count,
               unit * bounds[i].first, unit * bounds[i].last, unit * bounds[i].gap);
    }
    status = 0;
done:
    if (status)
        fprintf(stderr, "Cannot read all packet times from %s\n", path);
    free(bounds);
    av_packet_free(&packet);
    avformat_close_input(&fmt);
    return status;
}

int main(int argc, char **argv) {
    int failures = 0;
    for (int i = 1; i < argc; ++i)
        failures += probe(argv[i]);
    return argc < 2 || failures != 0;
}
