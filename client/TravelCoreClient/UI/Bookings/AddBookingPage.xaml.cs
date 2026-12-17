using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.IO;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Globalization;
using System.Linq;
using Microsoft.Win32;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    /// <summary>
    /// Interaction logic for AddBookingPage.xaml
    /// </summary>
    public partial class AddBookingPage : Page
    {
        private BookingDto? _existing;
        private bool _readOnly;
        private bool _allowCompletion;

        public AddBookingPage(BookingDto booking) : this(booking, readOnly: false)
        {
        }

        public AddBookingPage(BookingDto booking, bool readOnly)
            : this(
                booking,
                readOnly,
                allowCompletion: readOnly && booking.Status == "confirmed")
        {
        }

        public AddBookingPage(
            BookingDto booking, bool readOnly, bool allowCompletion) : this()
        {
            _existing = booking;
            _readOnly = readOnly;
            _allowCompletion = allowCompletion;
            if (readOnly)
                PageTitleText.Text = allowCompletion
                    ? "Документы бронирования"
                    : "Результат бронирования";
        }

        private const int LastStep = 8;

        // Что отправляем серверу для каждого шага клиента (индекс = номер шага - 1)
        private static readonly string[] ServerStepNames =
        {
            "tour",       // 1. Тур
            "tour",       // 2. Бронь (на сервере отдельного шага нет)
            "travelers",  // 3. Путешественники
            "hotels",     // 4. Отель
            "flights",    // 5. Перелёт
            "payment",    // 6. Оплата
            "review",     // 7. Подтверждение
            "documents",  // 8. Документы
        };

        // Что приходит с сервера -> номер шага клиента (для восстановления брони)
        private static readonly Dictionary<string, int> StepByName =
            new(StringComparer.OrdinalIgnoreCase)
            {
                ["tour"] = 2,
                ["travelers"] = 3,
                ["hotels"] = 4,
                ["flights"] = 5,
                ["visa"] = 5,
                ["payment"] = 6,
                ["review"] = 7,
                ["documents"] = 8,
            };

        private static readonly (string Title, string Description)[] StepTexts =
        {
            ("Шаг 1. Выбор тура",         "Выберите направление и даты поездки."),
            ("Шаг 2. Бронирование",       "Проверьте данные бронирования."),
            ("Шаг 3. Путешественники",    "Добавьте клиентов, которые поедут в этом туре."),
            ("Шаг 4. Отель",              "Необязательно: подберите проживание."),
            ("Шаг 5. Перелёт",            "Необязательно: добавьте перелёт вручную."),
            ("Шаг 6. Оплата",             "Создайте платёж по бронированию."),
            ("Шаг 7. Подтверждение",      "Проверьте итог бронирования."),
            ("Шаг 8. Документы",          "Документы по поездке."),
        };

        private static string StepName(int step) => ServerStepNames[step - 1];

        private static readonly Brush ActiveCircleBrush = Frozen(0x1E, 0x3A, 0x5F);
        private static readonly Brush IdleCircleBrush = Frozen(0xE8, 0xED, 0xF4);
        private static readonly Brush IdleTextBrush = Frozen(0x64, 0x74, 0x8B);

        private int _currentStep = 1;
        private bool _toursLoaded;
        private bool _updatingTripDates;
        private bool _tripDatesManuallyChanged;
        private BookingDto? _booking;
        private bool _paymentSucceeded;
        private bool _confirmationLoaded;
        private bool _isCompleting;
        private readonly ObservableCollection<ManualFlightSegmentInput> _manualFlightSegments = new();

        private sealed record FlightTravelerChoice(int Id, int ClientId, string DisplayName);
        private sealed record BookingFlightRow(
            int ItemId,
            int TravelerId,
            string TravelerName,
            string Route,
            string Departure,
            string Arrival,
            decimal Price,
            string Currency);
        private sealed record DocumentTravelerDownload(
            int TravelerId,
            string FullName,
            bool HasFlights,
            string ButtonText);

        private async Task LoadClientsAsync()
        {
            try
            {
                var clients = await ClientsService.GetAllAsync();
                _clients = clients.ToList();

                ClientBox.DisplayMemberPath = nameof(ClientDto.FullName);
                ClientBox.SelectedValuePath = nameof(ClientDto.Id);
                ClientBox.ItemsSource = _clients;
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Ошибка загрузки клиентов: {ex.Message}");
            }
        }
        public AddBookingPage()
        {
            InitializeComponent();
            ManualSegmentsItemsControl.ItemsSource = _manualFlightSegments;
            _manualFlightSegments.Add(new ManualFlightSegmentInput());
        }

        private static Brush Frozen(byte r, byte g, byte b)
        {
            var brush = new SolidColorBrush(Color.FromRgb(r, g, b));
            brush.Freeze();
            return brush;
        }

        // ───────────── Загрузка ─────────────

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            if (_readOnly)
            {
                try
                {
                    await LoadClientsAsync();
                    if (_booking == null)
                    {
                        _booking = _existing;
                        _existing = null;
                    }
                    ShowStep(8);
                }
                catch (Exception ex)
                {
                    ShowError($"Не удалось загрузить данные: {ex.Message}");
                }
                return;
            }

            ShowStep(_currentStep);

            if (_toursLoaded)
                return;

            try
            {
                await LoadToursAsync();
                await LoadClientsAsync();
                _toursLoaded = true;

                if (_existing != null)
                {
                    RestoreExisting(_existing);
                    _existing = null;   // восстанавливаем один раз
                }
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось загрузить данные: {ex.Message}");
            }
        }
        private async Task LoadToursAsync()
        {
            var tours = await BookingWizardService.GetToursAsync();
            DestinationBox.ItemsSource = tours;
        }
        private void RestoreExisting(BookingDto b)
        {
            // чтобы SaveDraftAsync не создавал дубликат
            _booking = b;

            // шаг 1: тур и даты
            var tours = (IEnumerable<BookingTourDto>)DestinationBox.ItemsSource;
            var tour = tours.FirstOrDefault(t => t.Id == b.TourId);
            if (tour == null)
            {
                ShowError("Тур этого бронирования неактивен или удалён.");
                return;
            }
            DestinationBox.SelectedItem = tour;

            DateTime? departure = b.DepartureDate?.ToDateTime(TimeOnly.MinValue);
            DateTime? ret = b.ReturnDate?.ToDateTime(TimeOnly.MinValue);
            if (string.Equals(tour.Type, "hot", StringComparison.OrdinalIgnoreCase))
            {
                departure ??= tour.StartDate == default ? null : tour.StartDate;
                ret ??= tour.EndDate == default ? null : tour.EndDate;
            }
            SetTripDates(departure, ret, manuallyChanged: true);

            // шаг 2: клиент и даты брони
            PrepareBookingStep();
            ClientBox.SelectedValue = b.OrganizerClientId;

            // переход на сохранённый шаг
            int step = StepByName.TryGetValue(b.CurrentStep, out var s) ? s : 2;
            ShowStep(Math.Clamp(step, 1, LastStep));
        }

        // ───────────── Навигация ─────────────

        private async void Next_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            NextButton.IsEnabled = false;

            try
            {
                switch (_currentStep)
                {
                    case 1:
                        if (!ValidateTourStep())
                            return;

                        PrepareBookingStep();
                        await AdvanceToAsync(2);   // _booking может быть null, тогда просто переход
                        break;

                    case 2:
                        if (!ValidateBookingStep())
                            return;

                        await SaveDraftAsync();    // создаёт бронь, если её ещё нет
                        await AdvanceToAsync(3);
                        break;

                    case 6:
                        if (!_paymentSucceeded)
                        {
                            ShowError("Сначала завершите оплату.");
                            return;
                        }
                        await AdvanceToAsync(7);
                        break;

                    case 7:
                        if (!_confirmationLoaded || _booking?.Status != "confirmed")
                        {
                            ShowError("Бронирование ещё не подтверждено.");
                            return;
                        }
                        await AdvanceToAsync(8);
                        break;

                    case LastStep:
                        NavigationService?.GoBack();
                        break;

                    default:
                        await AdvanceToAsync(_currentStep + 1);
                        break;
                }
            }
            catch (Exception ex)
            {
                ShowError(ex.Message);
            }
            finally
            {
                UpdateNextButton();
            }
        }

        private void Back_Click(object sender, RoutedEventArgs e)
        {
            if (_currentStep > 1)
                ShowStep(_currentStep - 1);
        }

        private void Cancel_Click(object sender, RoutedEventArgs e)
        {
            if (NavigationService?.CanGoBack == true)
                NavigationService.GoBack();
        }

        private void ShowStep(int step)
        {
            _currentStep = step;
            if (step is 1 or 2)
                ApplyTourDatesIfNeeded();

            TourPanel.Visibility = step == 1 ? Visibility.Visible : Visibility.Collapsed;
            BookingPanel.Visibility = step == 2 ? Visibility.Visible : Visibility.Collapsed;
            TravelersPanel.Visibility = step == 3 ? Visibility.Visible : Visibility.Collapsed;
            HotelPanel.Visibility = step == 4 ? Visibility.Visible : Visibility.Collapsed;
            FlightPanel.Visibility = step == 5 ? Visibility.Visible : Visibility.Collapsed;
            PlaceholderPanel.Visibility = step >= 6 ? Visibility.Visible : Visibility.Collapsed;
            PaymentPanel.Visibility = step == 6 ? Visibility.Visible : Visibility.Collapsed;
            ConfirmationPanel.Visibility = step == 7 ? Visibility.Visible : Visibility.Collapsed;
            DocumentsPanel.Visibility = step == 8 ? Visibility.Visible : Visibility.Collapsed;

            if (step == 3) RefreshTravelers();
            if (step == 4) _ = PrepareHotelStepAsync();
            if (step == 5) PrepareFlightStep();

            CurrentStepTitle.Text = StepTexts[step - 1].Title;
            CurrentStepDescription.Text = StepTexts[step - 1].Description;
            StepCounter.Text = $"Шаг {step} из {LastStep}";

            BackButton.IsEnabled = step > 1;
            NextButton.Content = step == LastStep ? "Выйти из мастера" : "Далее  →";

            HideError();
            UpdateStepper();
            UpdateNextButton();

            if (step == 6)
                PreparePaymentStep();
            else if (step == 7)
                _ = LoadConfirmationAsync();
            else if (step == 8)
                _ = LoadDocumentsAsync();
        }

        private void UpdateNextButton()
        {
            if (_isCompleting)
            {
                BackButton.IsEnabled = false;
                NextButton.IsEnabled = false;
                return;
            }

            if (_readOnly)
            {
                BackButton.IsEnabled = false;
                NextButton.IsEnabled = false;
                return;
            }

            NextButton.IsEnabled = _currentStep switch
            {
                6 => _paymentSucceeded,
                7 => _confirmationLoaded && _booking?.Status == "confirmed",
                _ => true
            };
        }

        private void PreparePaymentStep()
        {
            if (_booking == null)
                return;

            var hotels = _booking.Items
                .Where(item => item.ItemType == "hotel")
                .ToList();
            PaymentHotelsPanel.Visibility = hotels.Count > 0
                ? Visibility.Visible
                : Visibility.Collapsed;
            PaymentHotelsText.Text = string.Join(
                Environment.NewLine,
                hotels.Select(item =>
                {
                    var checkIn = item.CheckIn?.ToString("dd.MM.yyyy") ?? "—";
                    var checkOut = item.CheckOut?.ToString("dd.MM.yyyy") ?? "—";
                    var nights = item.CheckIn is DateOnly start && item.CheckOut is DateOnly end
                        ? (end.ToDateTime(TimeOnly.MinValue) - start.ToDateTime(TimeOnly.MinValue)).Days
                        : 0;
                    var money = FormatMoney(item.LineTotal, item.Currency);
                    return $"{item.Description}: {checkIn} — {checkOut}, {nights} ноч., " +
                        $"{item.Rooms?.ToString() ?? "—"} ном., {money}";
                }));

            var tourTotal = SumBookingItems("tour");
            var hotelTotal = SumBookingItems("hotel");
            var flightTotal = SumBookingItems("flight");
            PaymentBreakdownText.Text =
                $"Тур: {FormatMoney(tourTotal, _booking.Currency)}{Environment.NewLine}" +
                $"Отели: {FormatMoney(hotelTotal, _booking.Currency)}{Environment.NewLine}" +
                $"Перелёты: {FormatMoney(flightTotal, _booking.Currency)}{Environment.NewLine}" +
                $"Итого: {FormatMoney(_booking.TotalPrice, _booking.Currency)}";
            PaymentTotalText.Text = FormatMoney(_booking.TotalPrice, _booking.Currency);
            PaymentFlightsText.Text = FormatFlightsByTraveler();
            PaymentStatusText.Text = _paymentSucceeded
                ? $"Оплата выполнена. Статус бронирования: {_booking.Status}."
                : $"Статус бронирования: {_booking.Status}.";
            PaymentSuccessButton.IsEnabled = !_paymentSucceeded;
            PaymentFailureButton.IsEnabled = !_paymentSucceeded;
        }

        private async void PaymentSuccess_Click(object sender, RoutedEventArgs e) =>
            await ProcessPaymentAsync("succeeded");

        private async void PaymentFailure_Click(object sender, RoutedEventArgs e) =>
            await ProcessPaymentAsync("failed");

        private async Task ProcessPaymentAsync(string outcome)
        {
            HideError();
            if (_booking == null)
            {
                ShowError("Сначала создайте бронирование.");
                return;
            }

            PaymentSuccessButton.IsEnabled = false;
            PaymentFailureButton.IsEnabled = false;

            try
            {
                var payment = await BookingWizardService.CreateTestPaymentAsync(
                    _booking.Id,
                    Guid.NewGuid().ToString("N"));
                var result = await BookingWizardService.ProcessTestPaymentAsync(
                    payment.Payment.Id,
                    new TestPaymentResultRequestDto
                    {
                        EventId = Guid.NewGuid().ToString("N"),
                        Outcome = outcome,
                        Reason = outcome == "failed" ? "declined" : null
                    });

                _paymentSucceeded =
                    result.Payment.Status == "succeeded" &&
                    result.BookingStatus == "confirmed";
                PaymentStatusText.Text =
                    $"Результат оплаты: {result.Payment.Status}. Статус бронирования: {result.BookingStatus}.";
                _booking = await BookingWizardService.GetBookingAsync(_booking.Id);
                PreparePaymentStep();
                UpdateNextButton();
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось выполнить оплату: {ex.Message}");
                PaymentStatusText.Text = "Результат оплаты не получен.";
            }
            finally
            {
                PaymentSuccessButton.IsEnabled = !_paymentSucceeded;
                PaymentFailureButton.IsEnabled = !_paymentSucceeded;
                UpdateNextButton();
            }
        }

        private decimal SumBookingItems(string itemType) =>
            _booking?.Items
                .Where(item => item.ItemType == itemType)
                .Sum(item => item.LineTotal) ?? 0m;

        private static string FormatMoney(decimal amount, string currency) =>
            MoneyFormatter.Format(amount, currency);

        private async Task LoadConfirmationAsync()
        {
            _confirmationLoaded = false;
            ConfirmationStatusText.Text = "Загрузка статуса...";
            ConfirmationDetailsText.Text = "";
            UpdateNextButton();

            if (_booking == null)
            {
                ShowError("Бронирование не найдено.");
                return;
            }

            try
            {
                _booking = await BookingWizardService.GetBookingAsync(_booking.Id);
                ConfirmationStatusText.Text = _booking.Status == "confirmed"
                    ? "Бронирование подтверждено"
                    : $"Статус бронирования: {_booking.Status}";
                ConfirmationDetailsText.Text =
                    $"Бронь №{_booking.Id}\n" +
                    $"Итого: {FormatMoney(_booking.TotalPrice, _booking.Currency)}\n" +
                    $"Даты: {_booking.DepartureDate:dd.MM.yyyy} — {_booking.ReturnDate:dd.MM.yyyy}\n\n" +
                    FormatFlightsByTraveler();
                ConfirmationTravelersText.Text = FormatTravelersByName();
                _confirmationLoaded = _booking.Status == "confirmed";
                if (!_confirmationLoaded)
                    ShowError("Успешная оплата ещё не подтверждена сервером.");
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось загрузить подтверждение: {ex.Message}");
            }
            finally
            {
                UpdateNextButton();
            }
        }

        private async Task LoadDocumentsAsync()
        {
            if (_booking == null)
            {
                ShowError("Бронирование не найдено.");
                return;
            }

            try
            {
                _booking = await BookingWizardService.GetBookingAsync(_booking.Id);
                if (_allowCompletion && _booking.Status == "confirmed")
                    await RefreshPaymentStatusAsync(_booking);
                UpdateDocumentsDetails();
                DocumentsItemsGrid.ItemsSource = _booking.Items;
                var documentsAvailable = CanDownloadDocuments(_booking.Status);
                DocumentsDownloadsPanel.IsEnabled = documentsAvailable;
                DocumentsUnavailableText.Visibility = documentsAvailable
                    ? Visibility.Collapsed
                    : Visibility.Visible;

                var hotels = _booking.Items
                    .Where(item => item.ItemType == "hotel")
                    .ToList();
                DocumentsHotelsSection.Visibility = hotels.Count > 0
                    ? Visibility.Visible
                    : Visibility.Collapsed;
                DocumentsHotelsItemsControl.ItemsSource = hotels;

                var travelersWithFlights = _booking.Items
                    .Where(item => item.ItemType == "flight" && item.TravelerId.HasValue)
                    .Select(item => item.TravelerId!.Value)
                    .ToHashSet();
                DocumentsTicketsItemsControl.ItemsSource = _booking.Travelers
                    .Select(traveler =>
                    {
                        var hasFlights = travelersWithFlights.Contains(traveler.Id);
                        return new DocumentTravelerDownload(
                            traveler.Id,
                            GetClientFullName(traveler.ClientId),
                            hasFlights,
                            hasFlights ? "Скачать билеты" : "нет перелётов");
                    })
                    .ToList();
                UpdateCompletionControls();
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось загрузить данные бронирования: {ex.Message}");
            }
        }

        private async Task RefreshPaymentStatusAsync(BookingDto booking)
        {
            _paymentSucceeded = false;
            try
            {
                var successfulPayments = (await BookingWizardService
                    .GetBookingPaymentsAsync(booking.Id))
                    .Where(payment => payment.Status == "succeeded")
                    .ToList();
                _paymentSucceeded = successfulPayments.Count > 0 &&
                    successfulPayments.All(payment =>
                        !payment.RequiresManualReview &&
                        payment.Currency == booking.Currency) &&
                    successfulPayments.Sum(payment => payment.Amount) >=
                    booking.TotalPrice;
            }
            catch (Exception ex)
            {
                ShowError(
                    $"Не удалось проверить оплату: {ApiErrors.Describe(ex)}");
            }
        }

        private void UpdateDocumentsDetails()
        {
            if (_booking == null) return;
            DocumentsDetailsText.Text =
                $"Бронь №{_booking.Id}\n" +
                $"Статус: {_booking.Status}\n" +
                $"Сумма: {FormatMoney(_booking.TotalPrice, _booking.Currency)}\n" +
                $"Даты поездки: {_booking.DepartureDate:dd.MM.yyyy} — {_booking.ReturnDate:dd.MM.yyyy}\n" +
                $"Путешественники: {FormatTravelersByName()}\n\n" +
                FormatFlightsByTraveler();
        }

        private void UpdateCompletionControls()
        {
            var status = _booking?.Status;
            var confirmed = status == "confirmed";
            var canComplete = (!_readOnly || _allowCompletion) &&
                !_isCompleting &&
                confirmed &&
                _paymentSucceeded;
            CompleteBookingButton.IsEnabled = canComplete;
            CompleteBookingButton.ToolTip = status switch
            {
                "confirmed" when !_paymentSucceeded =>
                    "Для завершения требуется полная оплата.",
                "confirmed" when _readOnly && !_allowCompletion =>
                    "Откройте бронь через блок «В работе», чтобы завершить её.",
                "completed" => "Бронь уже завершена.",
                "cancelled" => "Бронь отменена.",
                "expired" => "Бронь истекла.",
                _ => null
            };
            CompletionStatusText.Text = status switch
            {
                "confirmed" when !_paymentSucceeded =>
                    "Для завершения требуется полная оплата.",
                "confirmed" when _paymentSucceeded =>
                    "Статус: подтверждено, оплата выполнена.",
                "confirmed" when _readOnly && !_allowCompletion =>
                    "Откройте бронь через блок «В работе», чтобы завершить её.",
                "completed" => "Бронь уже завершена.",
                "cancelled" => "Бронь отменена.",
                "expired" => "Бронь истекла.",
                null => "Статус бронирования пока не загружен.",
                _ => $"Статус: {status}. Для завершения нужны подтверждение и оплата."
            };
        }

        private async void CompleteBooking_Click(object sender, RoutedEventArgs e)
        {
            if (_isCompleting ||
                (_readOnly && !_allowCompletion) ||
                !_paymentSucceeded ||
                _booking is not { Status: "confirmed" } booking)
                return;

            var confirmation = MessageBox.Show(
                $"Завершить бронирование №{booking.Id}?\n" +
                "После завершения изменить бронь будет нельзя.",
                "Завершение бронирования",
                MessageBoxButton.YesNo,
                MessageBoxImage.Question);
            if (confirmation != MessageBoxResult.Yes) return;

            _isCompleting = true;
            CompleteBookingProgress.Visibility = Visibility.Visible;
            DocumentsDownloadsPanel.IsEnabled = false;
            UpdateCompletionControls();
            UpdateNextButton();
            try
            {
                _booking = await BookingWizardService.CompleteBookingAsync(booking.Id);
                UpdateDocumentsDetails();
                UpdateCompletionControls();
                MessageBox.Show(
                    $"Бронирование №{booking.Id} завершено.",
                    "Бронирование завершено",
                    MessageBoxButton.OK,
                    MessageBoxImage.Information);
                NavigationService?.Navigate(new BookingsPage());
            }
            catch (Exception ex)
            {
                ShowError(ApiErrors.Describe(ex));
            }
            finally
            {
                _isCompleting = false;
                CompleteBookingProgress.Visibility = Visibility.Collapsed;
                DocumentsDownloadsPanel.IsEnabled =
                    _booking != null && CanDownloadDocuments(_booking.Status);
                UpdateCompletionControls();
                UpdateNextButton();
            }
        }

        private static bool CanDownloadDocuments(string status) =>
            status is "confirmed" or "completed";

        private async void DownloadHotelVoucher_Click(object sender, RoutedEventArgs e)
        {
            if (sender is not Button button ||
                button.Tag is not int itemId ||
                _booking is not { } booking ||
                !CanDownloadDocuments(booking.Status))
                return;

            await SaveDocumentAsync(
                button,
                () => BookingWizardService.GetHotelVoucherAsync(booking.Id, itemId),
                $"voucher_booking{booking.Id}_hotel{itemId}.pdf");
        }

        private async void DownloadTravelerTickets_Click(object sender, RoutedEventArgs e)
        {
            if (sender is not Button button ||
                button.Tag is not int travelerId ||
                button.DataContext is not DocumentTravelerDownload { HasFlights: true } traveler ||
                _booking is not { } booking ||
                !CanDownloadDocuments(booking.Status))
                return;

            await SaveDocumentAsync(
                button,
                () => BookingWizardService.GetTravelerTicketsAsync(booking.Id, travelerId),
                $"tickets_booking{booking.Id}_traveler{traveler.TravelerId}.pdf");
        }

        private async Task SaveDocumentAsync(
            Button button,
            Func<Task<byte[]>> download,
            string fileName)
        {
            var wasEnabled = button.IsEnabled;
            button.IsEnabled = false;
            try
            {
                var content = await download();
                var dialog = new SaveFileDialog
                {
                    FileName = fileName,
                    Filter = "PDF files (*.pdf)|*.pdf",
                    DefaultExt = ".pdf",
                    AddExtension = true
                };
                if (dialog.ShowDialog() == true)
                {
                    await File.WriteAllBytesAsync(dialog.FileName, content);
                    MessageBox.Show($"Сохранено: {dialog.FileName}");
                }
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось скачать документ: {ApiErrors.Describe(ex)}");
            }
            finally
            {
                button.IsEnabled = wasEnabled &&
                    _booking != null &&
                    CanDownloadDocuments(_booking.Status);
            }
        }
        // ───────────── Шаг 5: перелёт ─────────────

        private void PrepareFlightStep()
        {
            if (_booking == null)
                return;

            FlightTravelerBox.DisplayMemberPath = nameof(FlightTravelerChoice.DisplayName);
            FlightTravelerBox.SelectedValuePath = nameof(FlightTravelerChoice.Id);
            FlightTravelerBox.ItemsSource = _booking.Travelers
                .Select(traveler => new FlightTravelerChoice(
                    traveler.Id,
                    traveler.ClientId,
                    GetClientFullName(traveler.ClientId)))
                .ToList();
            FlightTravelerBox.SelectedIndex = -1;
            FlightStatusText.Text = "";
            RefreshBookingFlights();
            UpdateFlightControls();
        }

        private void FlightTravelerBox_SelectionChanged(object sender, SelectionChangedEventArgs e) =>
            UpdateFlightControls();

        private void ManualFlightInput_TextChanged(object sender, TextChangedEventArgs e) =>
            UpdateFlightControls();

        private void ManualSegmentInput_TextChanged(object sender, TextChangedEventArgs e) =>
            UpdateFlightControls();

        private void AddManualSegment_Click(object sender, RoutedEventArgs e)
        {
            if (_manualFlightSegments.Count < 4)
                _manualFlightSegments.Add(new ManualFlightSegmentInput());
            UpdateFlightControls();
        }

        private void RemoveManualSegment_Click(object sender, RoutedEventArgs e)
        {
            if (_manualFlightSegments.Count > 1)
                _manualFlightSegments.RemoveAt(_manualFlightSegments.Count - 1);
            UpdateFlightControls();
        }

        private async void ManualFlightAdd_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            if (!TryBuildManualFlightRequest(out var request, out var error))
            {
                ShowError(error);
                return;
            }

            try
            {
                _booking = await BookingWizardService.AddManualFlightAsync(
                    _booking!.Id, request);
                FlightStatusText.Text =
                    $"Перелёт добавлен вручную. Итого по брони: " +
                    $"{FormatMoney(_booking.TotalPrice, _booking.Currency)}.";
                ClearManualFlightForm();
                RefreshBookingFlights();
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось добавить рейс: {ex.Message}");
            }
            finally
            {
                UpdateFlightControls();
            }
        }

        private async void FlightRemove_Click(object sender, RoutedEventArgs e)
        {
            if (_booking == null || (sender as Button)?.DataContext is not BookingFlightRow row)
                return;

            try
            {
                _booking = await BookingWizardService.RemoveFlightAsync(
                    _booking.Id, row.ItemId);
                RefreshBookingFlights();
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось удалить перелёт: {ex.Message}");
            }
        }

        private void RefreshBookingFlights()
        {
            if (_booking == null)
                return;

            var travelers = _booking.Travelers.ToDictionary(
                traveler => traveler.Id,
                traveler => GetClientFullName(traveler.ClientId));
            var flights = _booking.Items
                .Where(item => item.ItemType == "flight" && item.FlightSnapshot != null)
                .Select(item =>
                {
                    var itinerary = item.FlightSnapshot!.Itineraries.FirstOrDefault();
                    var travelerId = item.TravelerId ?? 0;
                    var travelerName = travelers.TryGetValue(travelerId, out var name)
                        ? name
                        : "Путешественник не указан";
                    return new BookingFlightRow(
                        item.Id,
                        travelerId,
                        travelerName,
                        $"{itinerary?.Origin ?? "?"} → {itinerary?.Destination ?? "?"}",
                        FormatFlightTime(itinerary?.DepartureAt),
                        FormatFlightTime(itinerary?.ArrivalAt),
                        item.LineTotal,
                        item.Currency);
                })
                .OrderBy(flight => flight.TravelerName)
                .ThenBy(flight => flight.Departure)
                .ToList();
            BookingFlightsGrid.ItemsSource = flights;
            var maxFlights = _booking.MaxFlights > 0 ? _booking.MaxFlights : 10;
            FlightCountText.Text = $"{flights.Count} из {maxFlights}";
            UpdateFlightControls();
        }

        private string FormatFlightsByTraveler()
        {
            if (_booking == null)
                return "Перелёты не добавлены.";

            var flightItems = _booking.Items
                .Where(item => item.ItemType == "flight" && item.FlightSnapshot != null)
                .ToList();
            if (flightItems.Count == 0)
                return "Перелёты не добавлены.";

            var lines = new List<string>();
            foreach (var traveler in _booking.Travelers)
            {
                var travelerFlights = flightItems
                    .Where(item => item.TravelerId == traveler.Id)
                    .ToList();
                if (travelerFlights.Count == 0)
                    continue;

                var travelerName = GetClientFullName(traveler.ClientId);
                lines.Add($"{travelerName}:");
                lines.AddRange(travelerFlights.Select(FormatFlightSummary));
            }

            var unassignedFlights = flightItems
                .Where(item => item.TravelerId == null ||
                    _booking.Travelers.All(traveler => traveler.Id != item.TravelerId))
                .ToList();
            if (unassignedFlights.Count > 0)
            {
                lines.Add("Путешественник не указан:");
                lines.AddRange(unassignedFlights.Select(FormatFlightSummary));
            }
            return string.Join(Environment.NewLine, lines);
        }

        private string FormatTravelersByName() =>
            _booking == null || _booking.Travelers.Count == 0
                ? "Путешественники не указаны."
                : string.Join(", ", _booking.Travelers.Select(
                    traveler => GetClientFullName(traveler.ClientId)));

        private string GetClientFullName(int clientId) =>
            _clients.FirstOrDefault(client => client.Id == clientId)?.FullName
            ?? "Клиент не найден";

        private static string FormatFlightSummary(BookingItemDto item)
        {
            var itinerary = item.FlightSnapshot?.Itineraries.FirstOrDefault();
            var route = $"{itinerary?.Origin ?? "?"} → {itinerary?.Destination ?? "?"}";
            return $"• {route}, {FormatFlightTime(itinerary?.DepartureAt)} – " +
                $"{FormatFlightTime(itinerary?.ArrivalAt)}, " +
                $"{FormatMoney(item.LineTotal, item.Currency)} (вручную)";
        }

        private static string FormatFlightTime(DateTimeOffset? time) =>
            time?.ToString("dd.MM.yyyy HH:mm") ?? "—";

        private static bool IsIataCode(string value) =>
            value.Length == 3 && value.All(character => character is >= 'A' and <= 'Z');

        private bool TryBuildManualFlightRequest(
            out ManualFlightRequestDto request,
            out string error)
        {
            request = new ManualFlightRequestDto();
            error = "Заполните данные ручного перелёта.";
            if (_booking == null || FlightTravelerBox.SelectedValue is not int travelerId)
            {
                error = "Выберите путешественника.";
                return false;
            }
            if (!decimal.TryParse(
                    ManualFlightPriceBox.Text.Trim(),
                    NumberStyles.Number,
                    CultureInfo.InvariantCulture,
                    out var price) || price <= 0)
            {
                error = "Укажите цену больше нуля.";
                return false;
            }
            var currency = ManualFlightCurrencyBox.Text.Trim().ToUpperInvariant();
            if (currency.Length != 3 || !currency.All(character => character is >= 'A' and <= 'Z'))
            {
                error = "Укажите трёхбуквенный код валюты.";
                return false;
            }

            request.TravelerId = travelerId;
            request.Price = price;
            request.Currency = currency;
            foreach (var segment in _manualFlightSegments)
            {
                var origin = segment.Origin.Trim().ToUpperInvariant();
                var destination = segment.Destination.Trim().ToUpperInvariant();
                if (!IsIataCode(origin) || !IsIataCode(destination))
                {
                    error = "Укажите трёхбуквенные IATA-коды для каждого сегмента.";
                    return false;
                }
                if (string.IsNullOrWhiteSpace(segment.Carrier))
                {
                    error = "Укажите авиакомпанию для каждого сегмента.";
                    return false;
                }
                if (!DateOnly.TryParseExact(
                        segment.DepartureDate.Trim(),
                        "dd.MM.yyyy",
                        CultureInfo.InvariantCulture,
                        DateTimeStyles.None,
                        out var departureDate) ||
                    !TimeOnly.TryParseExact(
                        segment.DepartureTime.Trim(),
                        "HH:mm",
                        CultureInfo.InvariantCulture,
                        DateTimeStyles.None,
                        out var departureTime) ||
                    !DateOnly.TryParseExact(
                        segment.ArrivalDate.Trim(),
                        "dd.MM.yyyy",
                        CultureInfo.InvariantCulture,
                        DateTimeStyles.None,
                        out var arrivalDate) ||
                    !TimeOnly.TryParseExact(
                        segment.ArrivalTime.Trim(),
                        "HH:mm",
                        CultureInfo.InvariantCulture,
                        DateTimeStyles.None,
                        out var arrivalTime))
                {
                    error = "Укажите дату в формате дд.мм.гггг и время в формате чч:мм.";
                    return false;
                }

                var departure = departureDate.ToDateTime(
                    departureTime, DateTimeKind.Unspecified);
                var arrival = arrivalDate.ToDateTime(
                    arrivalTime, DateTimeKind.Unspecified);
                if (arrival <= departure)
                {
                    error = "Прилёт должен быть позже вылета.";
                    return false;
                }
                request.Segments.Add(new ManualFlightSegmentDto
                {
                    Origin = origin,
                    Destination = destination,
                    DepartureAt = departure,
                    ArrivalAt = arrival,
                    Carrier = segment.Carrier.Trim(),
                    FlightNumber = string.IsNullOrWhiteSpace(segment.FlightNumber)
                        ? null
                        : segment.FlightNumber.Trim()
                });
            }
            return request.Segments.Count is >= 1 and <= 4;
        }

        private void UpdateFlightControls()
        {
            var flightCount = _booking?.Items.Count(item => item.ItemType == "flight") ?? 0;
            var maxFlights = _booking?.MaxFlights > 0 ? _booking.MaxFlights : 10;
            var underLimit = flightCount < maxFlights;
            ManualFlightAddButton.IsEnabled =
                underLimit &&
                FlightTravelerBox.SelectedValue is int &&
                TryBuildManualFlightRequest(out _, out _);
            AddManualSegmentButton.IsEnabled = _manualFlightSegments.Count < 4;
            RemoveManualSegmentButton.IsEnabled = _manualFlightSegments.Count > 1;
        }

        private void ClearManualFlightForm()
        {
            ManualFlightPriceBox.Clear();
            _manualFlightSegments.Clear();
            _manualFlightSegments.Add(new ManualFlightSegmentInput());
        }

        private void UpdateStepper()
        {
            for (int i = 1; i <= LastStep; i++)
            {
                var circle = (Border)FindName($"Step{i}Circle");
                var number = (TextBlock)circle.Child;
                var label = (TextBlock)FindName($"Step{i}Label");

                bool reached = i <= _currentStep;
                bool current = i == _currentStep;

                circle.Background = reached ? ActiveCircleBrush : IdleCircleBrush;
                number.Foreground = reached ? Brushes.White : IdleTextBrush;
                number.Text = i < _currentStep ? "✓" : i.ToString();

                label.Foreground = reached ? ActiveCircleBrush : IdleTextBrush;
                label.FontWeight = current ? FontWeights.SemiBold : FontWeights.Normal;
            }
        }
        private static int StepIndex(string? name) => name != null && StepByName.TryGetValue(name, out var s) ? s : 0;


        // Сохраняет шаг на сервере и переходит на него.
        // Шаг пишется только вперёд: если вернулись назад и снова нажали "Далее",
        // сохранённый прогресс не откатывается.
        private static readonly string[] ServerOrder =
            { "tour", "travelers", "hotels", "flights", "visa", "review", "payment", "documents" };

        private async Task AdvanceToAsync(int step)
        {
            if (_booking != null)
            {
                var from = Array.IndexOf(ServerOrder, _booking.CurrentStep);
                var to = Array.IndexOf(ServerOrder, StepName(step));

                for (int i = from + 1; i <= to; i++)
                    _booking = await BookingWizardService.SetBookingStepAsync(_booking.Id, ServerOrder[i]);
            }

            ShowStep(step);
        }

        // ───────────── Шаг 1: тур ─────────────

        private bool ValidateTourStep()
        {
            if (DestinationBox.SelectedItem == null)
            {
                ShowError("Выберите тур.");
                return false;
            }

            if (StartDatePicker.SelectedDate == null ||
                EndDatePicker.SelectedDate == null)
            {
                ShowError("Укажите даты поездки.");
                return false;
            }

            if (EndDatePicker.SelectedDate <= StartDatePicker.SelectedDate)
            {
                ShowError("Дата окончания должна быть позже даты начала.");
                return false;
            }

            return true;
        }

        private void DestinationBox_SelectionChanged(
            object sender, SelectionChangedEventArgs e)
        {
            if (DestinationBox.SelectedItem is not BookingTourDto)
                return;

            _tripDatesManuallyChanged = false;
            ApplyTourDatesIfNeeded();
        }

        private void TripDatePicker_SelectedDateChanged(
            object sender, SelectionChangedEventArgs e)
        {
            if (_updatingTripDates || sender is not DatePicker picker)
                return;

            var isDeparture = picker == StartDatePicker ||
                picker == BookingDepartureDatePicker;
            var departure = isDeparture
                ? picker.SelectedDate
                : StartDatePicker.SelectedDate;
            var returnDate = isDeparture
                ? EndDatePicker.SelectedDate
                : picker.SelectedDate;
            SetTripDates(departure, returnDate, manuallyChanged: true);
        }

        private void ApplyTourDatesIfNeeded()
        {
            if (_tripDatesManuallyChanged ||
                DestinationBox.SelectedItem is not BookingTourDto tour)
                return;

            var hasFixedDates =
                string.Equals(tour.Type, "hot", StringComparison.OrdinalIgnoreCase) &&
                tour.StartDate != default &&
                tour.EndDate != default;
            SetTripDates(
                hasFixedDates ? tour.StartDate : null,
                hasFixedDates ? tour.EndDate : null);
        }

        private void SetTripDates(
            DateTime? departure,
            DateTime? returnDate,
            bool? manuallyChanged = null)
        {
            _updatingTripDates = true;
            try
            {
                StartDatePicker.SelectedDate = departure;
                EndDatePicker.SelectedDate = returnDate;
                BookingDepartureDatePicker.SelectedDate = departure;
                BookingReturnDatePicker.SelectedDate = returnDate;
            }
            finally
            {
                _updatingTripDates = false;
            }

            if (manuallyChanged.HasValue)
                _tripDatesManuallyChanged = manuallyChanged.Value;
        }

        // ───────────── Шаг 2: бронь ─────────────

        private void PrepareBookingStep()
        {
            if (DestinationBox.SelectedItem is BookingTourDto tour)
                SelectedTourText.Text = tour.DisplayName;

            ApplyTourDatesIfNeeded();
            SetTripDates(StartDatePicker.SelectedDate, EndDatePicker.SelectedDate);
        }

        private bool ValidateBookingStep()
        {
            if(ClientBox.SelectedItem == null)
            {
                ShowError("Выберите клиента.");
                return false;
            }
            if (BookingDepartureDatePicker.SelectedDate == null ||
                BookingReturnDatePicker.SelectedDate == null)
            {
                ShowError("Укажите даты отправления и возвращения.");
                return false;
            }

            if (BookingReturnDatePicker.SelectedDate <= BookingDepartureDatePicker.SelectedDate)
            {
                ShowError("Дата возвращения должна быть позже даты отправления.");
                return false;
            }

            return true;
        }
        // ───────────── Шаги 3 и 4: общие поля ─────────────

        private List<ClientDto> _clients = new();
        private int _hotelsLoadedForCountry = -1;

        private sealed record TravelerRow(int ClientId, string FullName, string Role);

        // ───────────── Шаг 3: путешественники ─────────────

        private void RefreshTravelers()
        {
            if (_booking == null) return;

            var inBooking = _booking.Travelers.Select(t => t.ClientId).ToHashSet();

            TravelersGrid.ItemsSource = _booking.Travelers
                .Select(t => new TravelerRow(
                    t.ClientId,
                    GetClientFullName(t.ClientId),
                    t.ClientId == _booking.OrganizerClientId ? "Организатор" : "Путешественник"))
                .ToList();

            TravelerClientBox.DisplayMemberPath = nameof(ClientDto.FullName);
            TravelerClientBox.SelectedValuePath = nameof(ClientDto.Id);
            TravelerClientBox.ItemsSource = _clients.Where(c => !inBooking.Contains(c.Id)).ToList();
            TravelerClientBox.SelectedIndex = -1;
        }

        private async void TravelerAdd_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            if (_booking == null) { ShowError("Сначала создайте бронирование (шаг 2)."); return; }
            if (TravelerClientBox.SelectedValue is not int clientId)
            {
                ShowError("Выберите клиента.");
                return;
            }

            TravelerAddButton.IsEnabled = false;
            try
            {
                _booking = await BookingWizardService.AddTravelerAsync(_booking.Id, clientId);
                RefreshTravelers();
            }
            catch (Exception ex) { ShowError($"Не удалось добавить путешественника: {ex.Message}"); }
            finally { TravelerAddButton.IsEnabled = true; }
        }

        private async void TravelerRemove_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            if (_booking == null || TravelersGrid.SelectedItem is not TravelerRow row)
            {
                ShowError("Выберите путешественника в таблице.");
                return;
            }
            if (row.ClientId == _booking.OrganizerClientId)
            {
                ShowError("Организатора нельзя удалить из брони.");
                return;
            }

            try
            {
                _booking = await BookingWizardService.RemoveTravelerAsync(_booking.Id, row.ClientId);
                RefreshTravelers();
            }
            catch (Exception ex) { ShowError($"Не удалось удалить: {ex.Message}"); }
        }

        // ───────────── Шаг 4: отель ─────────────

        private async Task PrepareHotelStepAsync()
        {
            HotelCheckInPicker.SelectedDate ??= BookingDepartureDatePicker.SelectedDate;
            HotelCheckOutPicker.SelectedDate ??= BookingReturnDatePicker.SelectedDate;
            RefreshHotels();

            // Если выбран тур, но страна не определена (например, при восстановлении брони) — выходим
            if (DestinationBox.SelectedItem is not BookingTourDto tour) return;

            // Уже загружали отели для этой страны и список не пустой — повторно не грузим
            if (_hotelsLoadedForCountry == tour.CountryId && HotelBox.Items.Count > 0) return;

            try
            {
                var hotels = (await BookingWizardService.GetHotelsAsync(tour.CountryId))?.ToList()
                             ?? new List<BookingHotelDto>();

                System.Diagnostics.Debug.WriteLine(
                    $"[Hotels] CountryId={tour.CountryId}, loaded={hotels.Count}");

                // Подставьте реальное имя свойства с названием отеля в BookingHotelDto
                HotelBox.DisplayMemberPath = nameof(BookingHotelDto.Name);
                HotelBox.SelectedValuePath = nameof(BookingHotelDto.Id);
                HotelBox.ItemsSource = hotels;
                HotelBox.SelectedIndex = -1;

                // Запоминаем страну только при успешной загрузке
                _hotelsLoadedForCountry = tour.CountryId;

                if (hotels.Count == 0)
                    ShowError("Для страны выбранного тура нет доступных отелей.");
            }
            catch (Exception ex)
            {
                _hotelsLoadedForCountry = -1; // чтобы при следующем заходе на шаг попробовать снова
                ShowError($"Не удалось загрузить отели: {ex.Message}");
            }
        }

        private void RefreshHotels()
        {
            HotelsGrid.ItemsSource = _booking?.Items.Where(i => i.HotelId != null).ToList();
        }

        private async void HotelAdd_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            if (_booking == null) { ShowError("Сначала создайте бронирование (шаг 2)."); return; }
            if (HotelBox.SelectedItem is not BookingHotelDto hotel)
            {
                ShowError("Выберите отель.");
                return;
            }
            if (HotelCheckInPicker.SelectedDate is not DateTime checkIn ||
                HotelCheckOutPicker.SelectedDate is not DateTime checkOut)
            {
                ShowError("Укажите даты заезда и выезда.");
                return;
            }
            if (checkOut <= checkIn)
            {
                ShowError("Дата выезда должна быть позже даты заезда.");
                return;
            }
            if (!int.TryParse(HotelRoomsBox.Text, out var rooms) || rooms < 1)
            {
                ShowError("Количество номеров должно быть не меньше 1.");
                return;
            }

            HotelAddButton.IsEnabled = false;
            try
            {
                _booking = await BookingWizardService.AddHotelAsync(_booking.Id, new BookingHotelRequestDto
                {
                    HotelId = hotel.Id,
                    CheckIn = DateOnly.FromDateTime(checkIn),
                    CheckOut = DateOnly.FromDateTime(checkOut),
                    Rooms = rooms
                });
                RefreshHotels();
            }
            catch (Exception ex) { ShowError($"Не удалось добавить отель: {ex.Message}"); }
            finally { HotelAddButton.IsEnabled = true; }
        }

        private async void HotelRemove_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            if (_booking == null || HotelsGrid.SelectedItem is not BookingItemDto item)
            {
                ShowError("Выберите отель в таблице.");
                return;
            }

            try
            {
                _booking = await BookingWizardService.RemoveHotelAsync(_booking.Id, item.Id);
                RefreshHotels();
            }
            catch (Exception ex) { ShowError($"Не удалось удалить: {ex.Message}"); }
        }
        private async Task SaveDraftAsync()
        {
            if(_booking != null)
            {
                return;
            }
            var tour = (BookingTourDto)DestinationBox.SelectedItem!;
            var client = (ClientDto)ClientBox.SelectedItem!;
            _booking = await BookingWizardService.CreateBookingAsync(new BookingCreateRequestDto
            {
                OrganizerClientId = client.Id,
                TourId = tour.Id,
                TravelerIds = new List<int> { client.Id },
                DepartureDate = DateOnly.FromDateTime(BookingDepartureDatePicker.SelectedDate!.Value),
                ReturnDate = DateOnly.FromDateTime(BookingReturnDatePicker.SelectedDate!.Value)
            });
        }


        // ───────────── Ошибки ─────────────

        private void ShowError(string message)
        {
            ErrorText.Text = message;
            ErrorBanner.Visibility = Visibility.Visible;
        }

        private void HideError()
        {
            ErrorBanner.Visibility = Visibility.Collapsed;
        }
    }
}