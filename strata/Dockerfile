ARG CUDA_VERSION=13.3.0
ARG PORT=8081

FROM nvidia/cuda:${CUDA_VERSION}-devel-ubuntu22.04 AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
git cmake build-essential curl ca-certificates libcurl4-openssl-dev python3 python3-venv \
&& rm -rf /var/lib/apt/lists/*

WORKDIR /src
RUN git clone --recursive https://github.com/Niko1221/Strata.git . \
&& git log -1 --format=%cd

ARG CUDA_ARCHITECTURES="75;80;86;89;120"
ARG BUILD_VISION=1

# build tools and llama.cpp at the commit the project pins, same as the project's own Dockerfile
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt -r requirements-build.txt
ENV PATH=/venv/bin:$PATH
RUN /venv/bin/python -c "import setup; print(setup.get_llama_cpp())"

# compile the engine (strata, strata_kq) and the image encoder (strata-vision)
RUN set -e; \
    real=""; for a in $(echo "$CUDA_ARCHITECTURES" | tr ';,' '  '); do real="$real;${a}-real"; done; real=${real#;}; \
    last=$(echo "$CUDA_ARCHITECTURES" | tr ';,' '  ' | awk '{print $NF}'); \
    sm60=OFF; for a in $(echo "$CUDA_ARCHITECTURES" | tr ';,' '  '); do if [ "$a" -lt 75 ]; then sm60=ON; fi; done; \
    cmake -G Ninja -S . -B build -DCMAKE_BUILD_TYPE=Release -DSTRATA_ENABLE_CUDA=ON -DSTRATA_BUILD_TESTS=OFF \
        -DSTRATA_EXPERIMENTAL_SM60=$sm60 \
        -DSTRATA_NATIVE_EXPERTS=ON -DSTRATA_PORTABLE=ON -DSTRATA_Q6K_EXPERTS=ON -DSTRATA_MMQ_KQUANTS=ON \
        "-DCMAKE_CUDA_ARCHITECTURES=${real};${last}-virtual" -DSTRATA_GGML_DIR=/src/third_party/llama.cpp; \
    cmake --build build --target strata strata_kq -j "$(nproc)"; \
    if [ "$BUILD_VISION" = "1" ]; then \
      cmake -G Ninja -S tools/vision -B build-vision -DCMAKE_BUILD_TYPE=Release -DLLAMA_DIR=/src/third_party/llama.cpp \
          -DSTRATA_VISION_CUDA=ON -DSTRATA_PORTABLE=ON -DGGML_CUDA_NCCL=OFF "-DCMAKE_CUDA_ARCHITECTURES=${real};${last}-virtual"; \
      cmake --build build-vision --target strata-vision -j "$(nproc)"; \
    fi

# collect the binaries and the CUDA libraries they load into /out (copied to /src in the runtime image)
RUN set -e; \
    mkdir -p /out; \
    cp build/strata build/libstrata_kq.so /out/; \
    if [ "$BUILD_VISION" = "1" ]; then cp build-vision/bin/strata-vision /out/; fi; \
    python3 packaging/collect_libs.py --binary build/strata --search /usr/local/cuda/lib64 --out /out --also 'libcublasLt.so*'

# the Terminal (the strata CLI and the API server), as the project packages it: its own Python and dependencies
RUN set -e; \
    python3 packaging/package_terminal.py --out /tmp/terminal --cache /tmp/cache; \
    mkdir -p /out/terminal; \
    tar -xzf /tmp/terminal/strata-terminal-*-linux-x86_64.tar.gz -C /out/terminal --strip-components=1

FROM nvidia/cuda:${CUDA_VERSION}-runtime-ubuntu22.04
ARG PORT

ENV DEBIAN_FRONTEND=noninteractive
ENV LD_LIBRARY_PATH=/src:$LD_LIBRARY_PATH
ENV PATH="/src/terminal/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
libgomp1 \
ca-certificates \
aria2 \
libatomic1 \
libnuma1 \
&& rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY --from=builder /out/ /src/
WORKDIR /app

EXPOSE ${PORT}

CMD ["tail", "-f", "/dev/null"]
