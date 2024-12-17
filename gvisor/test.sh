set -e

ROOT=$(pwd)

install_gvisor() {
    # Check if we have runsc in the system
    if [ -x "$(command -v runsc)" ]; then
        echo "runsc is already installed"
        return
    fi

    # https://gvisor.dev/docs/user_guide/install/#install-latest
    ARCH=$(uname -m)
    URL=https://storage.googleapis.com/gvisor/releases/release/latest/${ARCH}
    wget ${URL}/runsc ${URL}/runsc.sha512 \
    ${URL}/containerd-shim-runsc-v1 ${URL}/containerd-shim-runsc-v1.sha512
    sha512sum -c runsc.sha512 \
    -c containerd-shim-runsc-v1.sha512
    rm -f *.sha512
    chmod a+rx runsc containerd-shim-runsc-v1
    sudo mv runsc containerd-shim-runsc-v1 /usr/local/bin
}

build_rootfs() {
  if [ ! -d "rootfs" ]; then 
		wget -q https://dl-cdn.alpinelinux.org/alpine/v3.18/releases/x86_64/alpine-minirootfs-3.18.4-x86_64.tar.gz; \
		mkdir -p rootfs; \
		tar -xzf alpine-minirootfs-3.18.4-x86_64.tar.gz -C rootfs; \
		rm -f alpine-minirootfs-3.18.4-x86_64.tar.gz; \
    cp /etc/resolv.conf rootfs/etc/resolv.conf # Ensure DNS works in chroot
    sudo chroot rootfs /bin/sh -c "apk update && apk add --no-cache python3"; \
	fi
}

run_gvisor() {
  sudo runc run test-container
}

copy_config() {
  sed "s|\$CWD|$(pwd)|g" $ROOT/config.json > config.json
}

test_on_host() {
  cd $ROOT

  rm -rf test/host_tests
  mkdir -p test/host_tests
  cd test/host_tests
  cp $ROOT/engine.py .

  rows=$1
  mode=$2
  if [ -z "$rows" ]; then
    rows=1000
  fi
  if [ -z "$mode" ]; then
    mode="normal"
  fi


  python3 engine.py ./file.db $rows $mode
}

test_under_gvisor() {
  cd $ROOT

  echo "############## Testing gvisor normal ##############"
  install_gvisor
  build_rootfs
  sudo rm -rf test/gvisor_tests
  mkdir -p test/gvisor_tests
  cd test/gvisor_tests
  cp -R $ROOT/rootfs .
  copy_config
  mkdir data
  touch data/file.txt

  # Allow recursive permission 777 to data
  sudo chmod -R 777 data

  mkdir app
  cp $ROOT/engine.py app

  rows=$1
  mode=$2
  if [ -z "$rows" ]; then
    rows=1000
  fi
  if [ -z "$mode" ]; then
    mode="normal"
  fi


  build_run_sh $rows $mode
  run_gvisor
}

build_run_sh() {
  # Read number of rows from arguments
  rows=$1
  mode=$2

  # Provide default parameters, 1000 and normal
  if [ -z "$rows" ]; then
    rows=1000
  fi
  if [ -z "$mode" ]; then
    mode="normal"
  fi

  echo "python3 engine.py /sandbox/data/file.db $rows $mode" > app/run.sh
}

sudo rm -rf test

echo "############## Testing JOURNAL MODE on host ##############"
test_on_host 5000 normal
echo "############## Testing JOURNAL MODE under gvisor ##############"
test_under_gvisor 5000 normal

echo "############## Testing WAL MODE on host ##############"
test_on_host 5000 wal
echo "############## Testing WAL MODE under gvisor ##############"
test_under_gvisor 5000 wal

