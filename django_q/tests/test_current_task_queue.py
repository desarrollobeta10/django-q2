import uuid
from multiprocessing import Event, Value
from queue import Empty
from time import sleep
from unittest import mock

import pytest

from django_q.cluster import Sentinel
from django_q.queues import Queue
from django_q.worker import worker


def spawned_current_task_queue():
    sentinel = Sentinel(
        Event(), Event(), uuid.uuid4(), broker=mock.MagicMock(), start=False
    )
    with mock.patch.object(sentinel, "spawn_process") as spawn_process:
        sentinel.spawn_worker()
    return spawn_process.call_args.args[5]


def delay_feeder(queue, seconds=0.3):
    send_bytes = queue._send_bytes

    def delayed_send_bytes(obj):
        sleep(seconds)
        send_bytes(obj)

    queue._send_bytes = delayed_send_bytes


def make_task(name, func, *args):
    return {
        "id": uuid.uuid4().hex,
        "name": name,
        "func": func,
        "args": args,
        "kwargs": {},
    }


def run_worker(current_task_queue, *tasks):
    task_queue = Queue()
    for task in (*tasks, "STOP"):
        task_queue.put(task)
    with mock.patch("django_q.worker.close_old_django_connections"):
        worker(task_queue, Queue(), Value("f", -1), None, current_task_queue)


sentinel_view = {}


def look_as_sentinel():
    current_task_queue = sentinel_view["queue"]
    task = current_task_queue.get(timeout=2)
    sentinel_view["seen"].append(task["name"])
    current_task_queue.put(task)


def test_sentinel_sees_the_running_task_after_a_quick_one():
    current_task_queue = spawned_current_task_queue()
    delay_feeder(current_task_queue)
    sentinel_view.update(queue=current_task_queue, seen=[])

    run_worker(
        current_task_queue,
        make_task("quick", "math.copysign", 1, -1),
        make_task("running", f"{__name__}.look_as_sentinel"),
    )

    assert sentinel_view["seen"] == ["running"]


def test_finished_task_does_not_stay_in_current_task_queue():
    current_task_queue = spawned_current_task_queue()
    delay_feeder(current_task_queue)

    run_worker(current_task_queue, make_task("quick", "math.copysign", 1, -1))

    with pytest.raises(Empty):
        current_task_queue.get(timeout=1)
