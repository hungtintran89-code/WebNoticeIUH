workers = 1
threads = 4
timeout = 180


def post_worker_init(worker):
    import os
    import threading

    from configuration import bootstrap_from_env
    from worker import start_background

    if os.getenv("IUH_NETWORK_DIAGNOSTICS") == "1":
        from tools.diagnose_iuh_network import log_probe

        threading.Thread(target=log_probe, name="iuh-network-probe", daemon=True).start()
    bootstrap_from_env()
    start_background()


def worker_exit(server, worker):
    from worker import stop_background

    stop_background()
