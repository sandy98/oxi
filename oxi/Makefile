# 🚀 DETECCIÓN NATIVA DE VERSIÓN
PYTHON_VERSION := $(shell python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')

PYTHON_CONFIG := python$(PYTHON_VERSION)-config

CFLAGS := $(shell $(PYTHON_CONFIG) --cflags)
LFLAGS := $(shell $(PYTHON_CONFIG) --ldflags --embed)

HAVE_OPENSSL := $(shell pkg-config --exists openssl 2>/dev/null && echo 1 || echo 0)
ifeq ($(HAVE_OPENSSL),1)
    CFLAGS += -DOXI_ENABLE_TLS $(shell pkg-config --cflags openssl)
    LFLAGS += $(shell pkg-config --libs openssl)
endif

all: server

server: src/server.cpp src/server.hpp src/request.hpp
	@echo "Compiling src/server.cpp with C++23, Python $(PYTHON_VERSION) embedding (OpenSSL TLS=$(HAVE_OPENSSL))..."
	$(CXX) -std=c++23 src/server.cpp $(CFLAGS) -o server $(LFLAGS)

clean:
	$(RM) server
	# Restore the stub so the package is in its original state
	cp server.stub server
	chmod +x server

.PHONY: all clean