"""The question builder: turns one finished plan into candidate questions with answers.

What this does: holds the F1 (door reading) and F2 (escape reachability) question makers, the lock placement, the minimal pairs and the lock-guess baseline.
What it reads: plans (scene.json data) and the [questions] settings.
What it writes: nothing itself; the pipeline writes items under out/<run_id>/items/.
"""
