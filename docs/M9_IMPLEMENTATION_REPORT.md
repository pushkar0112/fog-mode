# M9 implementation report

The signature edition introduces an original brand mark, wordmark, favicon, loading state, collapsible desktop navigation, shared colour and motion tokens, and a richer journey overview. The dashboard prioritises disrupted journeys. Demo Lab now links its guided narrative to passenger comparison. Companion retry and duplicate-send protection and boarding rail and rendering refinements are included.

Existing risk calculations, rescue confirmation, provider grounding, AWS authentication and deployment infrastructure were preserved.

## Commits

See `git log --oneline` for the incremental implementation commits. The primary shell and identity commit is `605b7be`. Dashboard disruption prioritisation is `c65e3a7`. The backup branch is `codex/m9-backup-cherry`.

## Windows startup

Start Docker Desktop in Linux container mode. In PowerShell from the repository root run:

```powershell
.\Start-FogMode.cmd
```

To optionally load sample data, run `.\Start-FogMode.cmd setup` and answer the sample-data prompt. This replaces demo journeys and notifications. Open http://localhost:3000/demo and select Run all scenarios. Stop the stack with `.\Start-FogMode.cmd stop`.

## Limitations

Timetables and coach layouts can be simulated or illustrative. Seat inventory is not checked. GPU performance depends on hardware. No production AWS connectivity was verified in this milestone.
