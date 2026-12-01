# How many softlock fixes are of this kind

SoftLock sees one kind of softlock: the rules of items, doors, switches and the order of steps allow a dead end. How common is
that kind? Here are 56 fixes from the public patch notes of five games, each with its date and a link to the post.

| Game | Posts scanned | Fixes | yes | unclear | no |
|---|---|---|---|---|---|
| Hollow Knight: Silksong | 9 | 5 | 1 | 1 | 3 |
| Hollow Knight | 21 | 11 | 5 | 3 | 3 |
| Blasphemous 2 | 41 | 20 | 5 | 6 | 9 |
| Animal Well | 34 | 5 | 3 | 1 | 1 |
| Nine Sols | 62 | 15 | 3 | 2 | 10 |
| **Total** | **167** | **56** | **17** | **13** | **26** |

- **yes**: the line itself names a rule about items, keys, doors, gates, switches, quest steps or flags, the order of steps or visits,
  or a place one can enter but not leave.
- **unclear**: it may be such a rule, but the line does not say enough; often it names only a place or a symptom.
- **no**: the line names another cause: a boss or cutscene script, dialogue, physics or geometry, animation, timing of inputs, input
  device, menu, loading, crash, corrupted data.

**"yes" does not mean that SoftLock would have found it.** SoftLock was run on none of these games. A gate that does not open again
may be a script that failed, not a rule that was written so, and a tool that reads rules sees only the second. And a few of the
56 stop only a part of the game: 100% completion, an optional place, the last cutscene.

## How it was counted

- Games: five metroidvanias with public notes on Steam, chosen by hand. They are the genre closest to what SoftLock reads, so this
  is not the share in games in general, where it is likely to be lower.
- Source: the official feed of each game on Steam on 1 December 2026
  (`https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=<APP>&count=2000&maxlength=0&feeds=steam_community_announcements`,
  app ids 1030300, 367520, 2114740, 813230, 1809540). Posts that were published twice count once. Many of the posts are not patch notes.
- A script picked 78 lines, post titles included, with the pattern below. It misses fixes told in other words; at least two about
  doors that stay locked are in the same feeds and not here. A fix that was never announced is nowhere.
- Who decided: three separate runs of the coding agent named in the README. Each was given the 78 lines, the definitions above and one
  more class, "left out" (no fix; an enemy, a collider or a display is wrong; a save is lost; nothing says that the player is stopped),
  and not the answers of the others. They agreed on 73 of 78; the class shown is the majority, and 22 lines were left out by it.
  No person has rated the lines.
- Nothing was reproduced in the games. Each fix is told in our words; the original is behind the date.

```
soft[\s-]?lock|hard[\s-]?lock|\bstuck\b|\btrap(?:s|ped)? (?:the )?(?:player|you|in|behind)|\bplayers? .{0,40}trapped|trapped|unbeatable|unwinnable|locked (?:in|out|back|inside)|unopen|not re-?open|from staying open
|progress\w*\b.{0,80}\b(?:block|lock|prevent|stuck|stop|halt|impossible)
|\b(?:block|prevent|unable|impossible|cannot|can't|can’t|could not|couldn't|couldn’t|not able)\w*\b.{0,80}\b(?:progress|complet|proceed|continu|leav|exit|advanc|finish|beat|access|reach|enter|return|escape)
```

## The 56 fixes

| Game | Post | Where the player is stuck | Class |
|---|---|---|---|
| Hollow Knight: Silksong | [2025-09-12](https://store.steampowered.com/news/externalpost/steam_community_announcements/1810503566437654) | keeps floating after a down-bounce on some projectiles | no |
| Hollow Knight: Silksong | [2025-09-12](https://store.steampowered.com/news/externalpost/steam_community_announcements/1810503566437654) | the Lace battle hangs at its start after a tool is deflected | no |
| Hollow Knight: Silksong | [2025-09-22](https://store.steampowered.com/news/externalpost/steam_community_announcements/1811138915504928) | an ability used into a transition at the bottom of the screen | no |
| Hollow Knight: Silksong | [2025-10-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/1813041031353886) | some players stay cursed late in the game | unclear |
| Hollow Knight: Silksong | [2025-10-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/1813041031353886) | the opening sequence of the Grand Gate, when the Citadel was visited and some bellshrines were off | yes |
| Hollow Knight | [2017-03-09](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893229) | Kingdom's Edge, no more is said | unclear |
| Hollow Knight | [2017-03-09](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893229) | a battle that cannot be won | unclear |
| Hollow Knight | [2017-03-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893119) | behind a metal grate on the way out of a Colosseum trial | yes |
| Hollow Knight | [2017-03-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893119) | the battle gate does not stay open if the player beats the boss and dies at once | yes |
| Hollow Knight | [2017-03-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893119) | the battle gates of Isma's Grove stay shut on a second visit | yes |
| Hollow Knight | [2017-03-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893119) | locked into a City room when coming back to it | yes |
| Hollow Knight | [2017-03-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/4249665521682893119) | a gate after a battle does not open in some circumstances | yes |
| Hollow Knight | [2021-06-07](https://store.steampowered.com/news/externalpost/steam_community_announcements/4093189347056151647) | a pantheon battle does not end after the boss is beaten | no (2 of 3) |
| Hollow Knight | [2021-06-07](https://store.steampowered.com/news/externalpost/steam_community_announcements/4093189347056151647) | a dialogue box stays open | no |
| Hollow Knight | [2021-06-28](https://store.steampowered.com/news/externalpost/steam_community_announcements/4032392655076673127) | the end screen of a pantheon without a controller | no |
| Hollow Knight | [2026-02-05](https://store.steampowered.com/news/externalpost/steam_community_announcements/1823825466498013) | a room in the City of Tears, no more is said | unclear |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | a loop of teleporting mirrors | unclear |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | mirrors do not work after a hit at the end of an air dash | no |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | an attack or parry just before a cutscene | no |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | in the animation of an attack | no |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | locked out of a boss arena | unclear |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | after a boss fight, no more is said | unclear |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | enemies fall off the platform of an arena | no |
| Blasphemous 2 | [2023-09-21](https://store.steampowered.com/news/externalpost/steam_community_announcements/5219165352623860824) | an arena entered by teleport before its Prie-Dieu was activated | yes |
| Blasphemous 2 | [2024-11-07](https://store.steampowered.com/news/externalpost/steam_community_announcements/6148070194801599549) | a room in the Elevated Temples, no more is said | unclear |
| Blasphemous 2 | [2024-11-07](https://store.steampowered.com/news/externalpost/steam_community_announcements/6148070194801599549) | Mirabras of the Return to Port, "in certain circumstances" | unclear |
| Blasphemous 2 | [2024-12-03](https://store.steampowered.com/news/externalpost/steam_community_announcements/1784506359177799) | more Lumps of Gold handed in than required | yes |
| Blasphemous 2 | [2024-12-03](https://store.steampowered.com/news/externalpost/steam_community_announcements/1784506359177799) | the boss and the player die at the same moment | no |
| Blasphemous 2 | [2026-06-06](https://store.steampowered.com/news/externalpost/steam_community_announcements/1834602721194629) | a hit taken at the moment a boss is beaten | no |
| Blasphemous 2 | [2026-06-06](https://store.steampowered.com/news/externalpost/steam_community_announcements/1834602721194629) | a boss does not give the Key of Salt | yes |
| Blasphemous 2 | [2026-06-06](https://store.steampowered.com/news/externalpost/steam_community_announcements/1834602721194629) | in a slide attack | no |
| Blasphemous 2 | [2026-06-06](https://store.steampowered.com/news/externalpost/steam_community_announcements/1834602721194629) | an execution started before its prompt | no |
| Blasphemous 2 | [2026-06-06](https://store.steampowered.com/news/externalpost/steam_community_announcements/1834602721194629) | enemies of a combat trial do not become active | no |
| Blasphemous 2 | [2026-06-06](https://store.steampowered.com/news/externalpost/steam_community_announcements/1834602721194629) | City of the Blessed Name, when areas are reached by a jump earlier than intended | yes |
| Blasphemous 2 | [2026-06-23](https://store.steampowered.com/news/externalpost/steam_community_announcements/1835871199316007) | Mirabras of the Return to Port in fog | unclear |
| Blasphemous 2 | [2026-06-23](https://store.steampowered.com/news/externalpost/steam_community_announcements/1835871199316007) | The Cursed Letter, when an option was not selected on an Ascended playthrough (blocks 100% completion) | yes |
| Animal Well | [2024-05-09](https://store.steampowered.com/news/externalpost/steam_community_announcements/5768625435396323979) | a switch block room entered by one route with the bubble but without the disc | yes |
| Animal Well | [2024-05-13](https://store.steampowered.com/news/externalpost/steam_community_announcements/5768625435410900608) | the crow carries the player off the screen | no |
| Animal Well | [2024-05-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/5768625435415190994) | fireworks used more than once close the way to another part of the game | yes |
| Animal Well | [2024-05-23](https://store.steampowered.com/news/externalpost/steam_community_announcements/5741605105608651200) | breaking the large stalactite in the bat cave | unclear |
| Animal Well | [2024-06-14](https://store.steampowered.com/news/externalpost/steam_community_announcements/6890025005350641740) | behind a fallen stalactite, the disc out of reach | yes |
| Nine Sols | [2024-06-04](https://store.steampowered.com/news/externalpost/steam_community_announcements/5742731639348788105) | in a boss's realm the next platforms do not load | no |
| Nine Sols | [2024-06-18](https://store.steampowered.com/news/externalpost/steam_community_announcements/6890025005366642046) | a Root Node cannot be reached any more once it is missed | yes |
| Nine Sols | [2024-06-26](https://store.steampowered.com/news/externalpost/steam_community_announcements/5842939267305673419) | pools that can be fallen into and not left | yes |
| Nine Sols | [2024-06-26](https://store.steampowered.com/news/externalpost/steam_community_announcements/5842939267305673419) | a charged strike | no (2 of 3) |
| Nine Sols | [2024-07-18](https://store.steampowered.com/news/externalpost/steam_community_announcements/5969041959965028792) | the game crashes during a cutscene | no |
| Nine Sols | [2024-07-31](https://store.steampowered.com/news/externalpost/steam_community_announcements/5963413728331769349) | off the screen after a boss is beaten from afar | no |
| Nine Sols | [2024-07-31](https://store.steampowered.com/news/externalpost/steam_community_announcements/5963413728331769349) | hacking hangs | no (2 of 3) |
| Nine Sols | [2024-08-13](https://store.steampowered.com/news/externalpost/steam_community_announcements/5963414363408762424) | the hacking game hangs when it starts | no |
| Nine Sols | [2024-08-19](https://store.steampowered.com/news/externalpost/steam_community_announcements/6909171012608681048) | in a wall after being knocked out of a pot | no |
| Nine Sols | [2024-10-22](https://store.steampowered.com/news/externalpost/steam_community_announcements/6212244583193359269) | flowers needed for progress disappear | unclear |
| Nine Sols | [2024-10-28](https://store.steampowered.com/news/externalpost/steam_community_announcements/6212245217911946727) | obstacles stay after an enemy is killed with one particular weapon | yes |
| Nine Sols | [2024-10-30](https://store.steampowered.com/news/externalpost/steam_community_announcements/6146943657173867448) | a respawn point in the Abandoned Mines | unclear |
| Nine Sols | [2024-10-30](https://store.steampowered.com/news/externalpost/steam_community_announcements/6146943657173867448) | a fall at the end of the tutorial | no |
| Nine Sols | [2025-01-16](https://store.steampowered.com/news/externalpost/steam_community_announcements/1789039014323841) | an endless fall after the progress was corrupted | no |
| Nine Sols | [2025-02-12](https://store.steampowered.com/news/externalpost/steam_community_announcements/1791482680845128) | the progress is corrupted after the true ending, and the last cutscene cannot be seen properly | no |
