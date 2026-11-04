using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Collections.Generic;
using System.Linq;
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

        public AddBookingPage(BookingDto booking) : this()
        {
            _existing = booking;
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
            ("Шаг 5. Перелёт",            "Необязательно: подберите перелёт."),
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
        private BookingDto? _booking;
        private bool _paymentSucceeded;
        private bool _confirmationLoaded;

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

            var departure = b.DepartureDate?.ToDateTime(TimeOnly.MinValue) ?? tour.StartDate;
            var ret = b.ReturnDate?.ToDateTime(TimeOnly.MinValue) ?? tour.EndDate;
            StartDatePicker.SelectedDate = departure;
            EndDatePicker.SelectedDate = ret;

            // шаг 2: клиент и даты брони
            PrepareBookingStep();
            ClientBox.SelectedValue = b.OrganizerClientId;
            BookingDepartureDatePicker.SelectedDate = departure;
            BookingReturnDatePicker.SelectedDate = ret;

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
            NextButton.Content = step == LastStep ? "Завершить" : "Далее  →";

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

            PaymentTotalText.Text = $"{_booking.TotalPrice:N2} {_booking.Currency}";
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
                PaymentTotalText.Text = $"{_booking.TotalPrice:N2} {_booking.Currency}";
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
                    $"Итого: {_booking.TotalPrice:N2} {_booking.Currency}\n" +
                    $"Даты: {_booking.DepartureDate:dd.MM.yyyy} — {_booking.ReturnDate:dd.MM.yyyy}";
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
                DocumentsDetailsText.Text =
                    $"Бронь №{_booking.Id}\n" +
                    $"Статус: {_booking.Status}\n" +
                    $"Сумма: {_booking.TotalPrice:N2} {_booking.Currency}\n" +
                    $"Даты поездки: {_booking.DepartureDate:dd.MM.yyyy} — {_booking.ReturnDate:dd.MM.yyyy}\n" +
                    $"Путешественники: {string.Join(", ", _booking.Travelers.Select(t => $"Клиент #{t.ClientId}"))}";
                DocumentsItemsGrid.ItemsSource = _booking.Items;
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось загрузить данные бронирования: {ex.Message}");
            }
        }
        // ───────────── Шаг 5: перелёт ─────────────

        private void PrepareFlightStep()
        {
            // подставляем даты брони только если пользователь ещё ничего не менял
            FlightDeparturePicker.SelectedDate ??= BookingDepartureDatePicker.SelectedDate;
            FlightReturnPicker.SelectedDate ??= BookingReturnDatePicker.SelectedDate;

            var existing = _booking?.Items.FirstOrDefault(i => i.FlightSnapshot != null);
            FlightStatusText.Text = existing != null
                ? $"Рейс уже добавлен: {existing.Description}"
                : "";
        }

        private void FlightsGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            FlightAddButton.IsEnabled = FlightsGrid.SelectedItem is FlightRowViewModel;
        }

        private async void FlightSearch_Click(object sender, RoutedEventArgs e)
        {
            HideError();

            var origin = FlightOriginBox.Text.Trim().ToUpperInvariant();
            var destination = FlightDestinationBox.Text.Trim().ToUpperInvariant();

            if (origin.Length != 3 || destination.Length != 3)
            {
                ShowError("Укажите трёхбуквенные коды аэропортов (например, SVO и LED).");
                return;
            }
            if (origin == destination)
            {
                ShowError("Аэропорты вылета и прилёта должны отличаться.");
                return;
            }
            if (FlightDeparturePicker.SelectedDate is not DateTime dep)
            {
                ShowError("Выберите дату вылета.");
                return;
            }
            if (dep.Date < DateTime.Today)
            {
                ShowError("Дата вылета не может быть в прошлом.");
                return;
            }

            DateOnly? ret = null;
            if (FlightReturnPicker.SelectedDate is DateTime r)
            {
                if (r.Date < dep.Date)
                {
                    ShowError("Дата возврата не может быть раньше вылета.");
                    return;
                }
                ret = DateOnly.FromDateTime(r);
            }

            FlightSearchButton.IsEnabled = false;
            FlightStatusText.Text = "Поиск...";
            FlightsGrid.ItemsSource = null;

            try
            {
                var response = await BookingWizardService.SearchFlightsAsync(new FlightSearchRequestDto
                {
                    Origin = origin,
                    Destination = destination,
                    DepartureDate = DateOnly.FromDateTime(dep),
                    ReturnDate = ret,
                    Limit = 20,
                    PassengerCount = Math.Max(1, _booking?.Travelers.Count ?? 1)
                });

                if (response.Offers.Count == 0)
                {
                    var st = response.Providers.FirstOrDefault();
                    FlightStatusText.Text = st is { Status: not "success" }
                        ? st.Message ?? st.Status
                        : "На эти даты рейсов в кэше нет. Попробуйте другие даты или другой маршрут.";
                    return;
                }

                FlightsGrid.ItemsSource = response.Offers
                    .Select(o => new FlightRowViewModel(o))
                    .ToList();
                FlightStatusText.Text = $"Найдено рейсов: {response.Offers.Count}";
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось выполнить поиск: {ex.Message}");
                FlightStatusText.Text = "";
            }
            finally
            {
                FlightSearchButton.IsEnabled = true;
            }
        }

        private async void FlightAdd_Click(object sender, RoutedEventArgs e)
        {
            HideError();

            if (_booking == null)
            {
                ShowError("Сначала создайте бронирование (шаг 2).");
                return;
            }
            if (FlightsGrid.SelectedItem is not FlightRowViewModel row ||
                string.IsNullOrEmpty(row.Offer.SelectionToken))
            {
                ShowError("Выберите рейс. Если токен истёк, повторите поиск.");
                return;
            }
            if (row.Offer.PassengerCount != _booking.Travelers.Count)
            {
                ShowError("Число путешественников изменилось после поиска. Повторите поиск рейсов.");
                return;
            }

            FlightAddButton.IsEnabled = false;
            try
            {
                _booking = await BookingWizardService.AddFlightAsync(
                    _booking.Id,
                    new BookingFlightRequestDto
                    {
                        SelectionToken = row.Offer.SelectionToken!,
                        ConfirmPriceChange = false
                    });

                FlightStatusText.Text =
                    $"Рейс добавлен: {row.Route}, {row.Price:N2} {row.Currency} " +
                    $"({row.Offer.PassengerCount} пасс.). " +
                    $"Итого по брони: {_booking.TotalPrice:N2} {_booking.Currency}.";
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось добавить рейс: {ex.Message}");
            }
            finally
            {
                FlightAddButton.IsEnabled = FlightsGrid.SelectedItem is FlightRowViewModel;
            }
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

        // ───────────── Шаг 2: бронь ─────────────

        private void PrepareBookingStep()
        {
            if (DestinationBox.SelectedItem is BookingTourDto tour)
                SelectedTourText.Text = tour.DisplayName;

            BookingDepartureDatePicker.SelectedDate = StartDatePicker.SelectedDate;
            BookingReturnDatePicker.SelectedDate = EndDatePicker.SelectedDate;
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
                    _clients.FirstOrDefault(c => c.Id == t.ClientId)?.FullName ?? $"Клиент #{t.ClientId}",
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