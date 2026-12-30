workers = 1
threads = 4
timeout = 180


def post_worker_init(worker):
    from configuration import bootstrap_from_env
    from worker import start_background

    bootstrap_from_env()
    start_background()


def worker_exit(server, worker):
    from worker import stop_background

    stop_background()
