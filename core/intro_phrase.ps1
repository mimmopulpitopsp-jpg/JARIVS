$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$installed = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
$info = $installed | Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } | Select-Object -First 1
if (!$info) { $info = $installed | Select-Object -First 1 }
if (!$info) { throw 'Windows speech recognition unavailable' }
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($info)
$grammar = [System.Speech.Recognition.GrammarBuilder]::new()
$grammar.Culture = $info.Culture
$choices = [System.Speech.Recognition.Choices]::new()
if ($stopOnly) {
    $choices.Add([string[]]@("stop", "jarvis stop", "stop stop", "jarvis stop stop"))
} else {
    $choices.Add([string[]]@("daddy's home", "daddy is home", "daddys home", "wake up daddy's home", "wake up daddy is home", "jarvis daddy's home"))
}
$grammar.Append($choices)
$engine.LoadGrammar([System.Speech.Recognition.Grammar]::new($grammar))
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,16,1)
$stream = [IO.MemoryStream]::new()
[Console]::OpenStandardInput().CopyTo($stream)
$stream.Position = 0
$engine.SetInputToAudioStream($stream,$format)
$engine.InitialSilenceTimeout = [TimeSpan]::FromSeconds(5)
$engine.EndSilenceTimeoutAmbiguous = [TimeSpan]::FromMilliseconds(750)
$result = $engine.Recognize()
if ($result) { [Console]::WriteLine([int]($result.Confidence * 100)) } else { [Console]::WriteLine(0) }
$engine.Dispose()
