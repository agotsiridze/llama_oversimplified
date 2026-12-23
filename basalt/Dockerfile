ARG CUDA_VERSION=13.3.0
ARG PORT=8081

FROM nvidia/cuda:${CUDA_VERSION}-devel-ubuntu24.04 AS builder

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    git build-essential ninja-build curl ca-certificates python3-pip \
    && rm -rf /var/lib/apt/lists/*

# Ubuntu 24.04 ships CMake 3.28, Basalt needs 3.30+
RUN pip install --break-system-packages "cmake>=3.30"

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /src
RUN git clone --recursive https://github.com/jesdga95/basalt.git . \
    && git log -1 --format=%cd

RUN cmake --workflow --preset release
RUN test -f /src/bin/basalt || (echo "BUILD FAILED - binary not found" && exit 1)


FROM nvidia/cuda:${CUDA_VERSION}-runtime-ubuntu24.04
ARG PORT

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    ca-certificates \
    aria2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /src
COPY --from=builder /src/bin/ /src/bin/
COPY --from=builder /src/pyproject.toml /src/uv.lock /src/
COPY --from=builder /src/serve /src/serve
COPY --from=builder /src/data  /src/data
COPY --from=builder /src/tools /src/tools
RUN uv sync

ENV PATH=/src/bin:$PATH
WORKDIR /app

EXPOSE ${PORT}

CMD ["tail", "-f", "/dev/null"]
