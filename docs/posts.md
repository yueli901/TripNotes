# Posts

What the travellers of a trip send, and what a build does with it. A [Chinese version](posts.zh-CN.md) is also available.

A trip has members, listed under `members` in the story file: an identifier for each, with the name the book prints, such as `{"a": "Ana", "b": "Ben"}`. A post is what one member adds to the trip. `tripnotes post PROJECT FILE` keeps one post, or each post of a list, in the project's `trip/posts/`, and prints a receipt for each. A phone or a service keeps posts the same way, through `tripnotes.posts.accept`.

## A post

| Field | Holds |
| --- | --- |
| `id` | The post's identifier, chosen by the sender: up to 64 letters, digits, dots, hyphens and underscores, unique in the trip |
| `author` | The member who wrote it |
| `at` | When it was written, with its offset, such as `2026-06-04T08:05:00+01:00` |
| `text` | The words, as typed. A line break prints as a line break, and a blank line starts a paragraph |
| `photos` | The photographs the words are about, each as `{"sha256": ...}`, the SHA-256 of its file |
| `about` | What the post tells of, one of `{"day": "2026-06-03"}`, `{"moment": "2026-06-03T15:57"}` in the time of the trip, `{"photo": sha256}` and `{"post": id}` |
| `visible` | `trip`, the default: every member may see it. `author`: the author alone, and no other member's post may tell of it |
| `book` | `true`, the default, or `false` for a memo that stays out of the book |
| `corrects` | An earlier post by the same author. The fields this post holds replace those of that post, and `"about": null` clears what it told of |
| `withdraws` | An earlier post by the same author, which leaves every later build. A withdrawal holds nothing else |

A post holds words or photographs, unless it corrects or withdraws one. A field that is not in the table is refused, and so is a post by someone who is not a member.

## Receipts

Each post that is kept becomes one file, `trip/posts/000001.private.json` and on, numbered in the order of arrival. The file holds the post with its number under `seq` and its time of arrival in UTC under `received`. A receipt holds `id`, `author`, `seq`, `received` and `repeated`. A post sent again with the same identifier and the same contents is kept once: its receipt is the first one, with `repeated` true. The same identifier with other contents is refused, since a change is a new post that corrects the first. Posts are kept one at a time, under the lock `trip/.posting`. A build never takes that lock, so a post never waits for a build.

## In the book

A build reads every post, applies the corrections in order and leaves withdrawn posts out. A post with `book` false is a memo, and so is a post about a memo that says nothing of `book` itself. The words of every other post go into the diary once, as typed, under the author's name and the time of writing. Characters the type cannot set, such as emoji, are left out of print, and the review counts them under `diary.unprinted`. A trip with posts has a diary even when the story file holds no `diary`.

The first of these rules that holds places a post.

1. A post that names a day goes to that day, after the day's own entries.
2. A post that names a moment goes to that moment.
3. A post that names a photograph of the build goes to the time of that photograph.
4. A post that names another post goes with that post, to its day and its moment.
5. A post that shows photographs of the build goes to the time of the earliest of them.
6. Any other post goes to the time it was written, unless its opening names an earlier day as a recording's opening can (`--disable recap` switches this off).

Times are in the trip's zone when the build has `--zone`, and else in the time where the post was written. A moment in the small hours belongs to the day before. Photographs are found by their SHA-256 among the photographs of the build. One that the build does not hold yet, such as a photograph still on a phone, is counted under `posts.missing`, and the rules after it decide.

## What a build records

`record/posts.private.json` holds one entry for each post.

| Field | Meaning |
| --- | --- |
| `id`, `seq`, `author` | As in the post and its file |
| `written` | When it was written, in the time of the trip |
| `visible` | As in the post |
| `corrected` | How many corrections it has had |
| `photos` | Each photograph it shows, with `held`, whether this build has it, and `edit`, the SHA-256 of the edit made in Photos that is read in its place, when there is one |
| `outcome` | `diary`, `memo`, `withdrawn` or `photographs only` |
| `day`, `at` | For a post in the diary: the day and the moment it goes to |
| `by` | How that moment was found: `moment`, `photo`, `post`, `photos`, `day`, `recap` or `time` |

The trace lists under `posts` the posts that show each photograph. The review counts posts under `posts`: `received`, `corrections`, `withdrawn`, `memos`, `book` (posts with words in the diary), `photos` and `missing`. The revision of a build covers every post except its time of arrival.
